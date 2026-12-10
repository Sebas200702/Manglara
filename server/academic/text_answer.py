"""Respuestas escritas: modelo de texto con streaming, sin audio ni conexión Live.

API usada: google-genai `client.aio.models.generate_content_stream` (se espera la llamada y
se itera con `async for`), con `GenerateContentConfig(system_instruction=..., thinking_config=...)`.
`ThinkingConfig.thinking_level` (MINIMAL/LOW/MEDIUM/HIGH) controla el razonamiento; gemini-3.5-flash
piensa por defecto y eso retrasaba el primer texto ~3 s (ver docs "Gemini thinking" de ai.google.dev).
Caché explícita: `client.aio.caches.create(model, config=CreateCachedContentConfig(system_instruction, ttl))`
y `GenerateContentConfig(cached_content=nombre)`; el mínimo implícito/explícito es 4096 tokens.
"""
import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

DEFAULT_TEXT_MODEL = "gemini-3.5-flash"
DEFAULT_TEXT_LITE_MODEL = "gemini-3.5-flash-lite"
DEFAULT_THINKING_LEVEL = "minimal"
THINKING_LEVELS = {"minimal": "MINIMAL", "low": "LOW", "medium": "MEDIUM", "high": "HIGH"}
HISTORY_TURNS = 6          # últimos turnos de texto que se reenvían al modelo
HISTORY_TURN_CHARS = 2000  # tope por pregunta/respuesta guardada
HISTORY_TOTAL_CHARS = 12000
MAX_OUTPUT_TOKENS = 1024
CACHE_MIN_CHARS = 16000    # ~4096 tokens: por debajo el modelo no admite caché explícita
CACHE_TTL = "900s"
LITE_MAX_WORDS = 12
MODEL_PAUSE_SECONDS = 60   # un modelo que falló se evita durante este tiempo
FIRST_CHUNK_TIMEOUT = 8   # s: si el modelo no da texto a tiempo se reintenta con el principal
# Preguntas que piden razonar, comparar o desarrollar van siempre al modelo principal.
_COMPLEX = re.compile(
    r"\b(por qu[eé]|c[oó]mo|compar\w*|diferenc\w*|explic\w*|analiz\w*|relacion\w*|ejemplo\w*|"
    r"paso a paso|res[uú]m\w*|ventaja\w*|desventaja\w*|justific\w*|crit\w*|aplic\w*|calcul\w*)\b",
    re.IGNORECASE,
)


def thinking_config(level: str | None) -> types.ThinkingConfig | None:
    """Nivel de razonamiento por texto; "default" deja el del modelo, un valor inválido usa el mínimo."""
    value = (level or DEFAULT_THINKING_LEVEL).strip().lower()
    if value == "default":
        return None
    return types.ThinkingConfig(thinking_level=THINKING_LEVELS.get(value, THINKING_LEVELS[DEFAULT_THINKING_LEVEL]))


def is_simple_question(question: str) -> bool:
    """Heurística barata: corta, sin verbos de razonamiento y sin varias preguntas."""
    text = question.strip()
    return (len(text.split()) <= LITE_MAX_WORDS and text.count("?") + text.count("¿") <= 2
            and not _COMPLEX.search(text))


class TextTutor:
    """Estado efímero por socket: prompt académico, historial acotado y caché opcional de la fuente."""

    def __init__(self, api_key: str, model: str, system_prompt: str, client=None, *,
                 lite_model: str | None = None, thinking_level: str | None = None):
        self.client = client or genai.Client(api_key=api_key)
        self.model = model
        self.lite_model = lite_model or None
        self.system_prompt = system_prompt
        self.thinking = thinking_config(thinking_level)
        self.history: list[tuple[str, str]] = []
        self.last_usage: dict[str, int | str | None] = {}
        self._caches: dict[str, str] = {}      # modelo -> nombre de la caché explícita
        self._cache_tasks: dict[str, asyncio.Task] = {}
        self._paused: dict[str, float] = {}    # modelo -> instante hasta el que se evita

    def model_for(self, question: str) -> str:
        return self.lite_model if self.lite_model and is_simple_question(question) else self.model

    def _contents(self, question: str) -> list[types.Content]:
        kept, total = [], 0
        for past_question, past_answer in reversed(self.history[-HISTORY_TURNS:]):
            total += len(past_question) + len(past_answer)
            if total > HISTORY_TOTAL_CHARS:
                break
            kept.append((past_question, past_answer))
        contents = []
        for past_question, past_answer in reversed(kept):
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=past_question)]))
            contents.append(types.Content(role="model", parts=[types.Part.from_text(text=past_answer)]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=question)]))
        return contents

    def _config(self, model: str, cached: bool) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=None if cached else self.system_prompt,
            cached_content=self._caches.get(model) if cached else None,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            thinking_config=self.thinking,
        )

    async def _create_cache(self, model: str) -> None:
        """Crea la caché de la fuente en segundo plano; cualquier fallo se ignora (se usa el prompt normal)."""
        try:
            cache = await self.client.aio.caches.create(
                model=model,
                config=types.CreateCachedContentConfig(system_instruction=self.system_prompt, ttl=CACHE_TTL),
            )
            if cache and cache.name:
                self._caches[model] = cache.name
        except Exception as error:
            logger.info("Academic text cache unavailable: %s", type(error).__name__)

    def _warm_cache(self, model: str) -> None:
        if len(self.system_prompt) >= CACHE_MIN_CHARS and model not in self._cache_tasks:
            self._cache_tasks[model] = asyncio.create_task(self._create_cache(model))

    async def _open(self, model: str, question: str, cached: bool):
        """Abre el stream y espera su primer fragmento: un modelo que no responde a tiempo cuenta como fallo."""
        chunks = (await self._generate(model, question, cached)).__aiter__()
        try:
            return chunks, await chunks.__anext__()
        except StopAsyncIteration:
            return chunks, None  # respuesta vacía: el socket la reporta como EMPTY_ANSWER

    async def _generate(self, model: str, question: str, cached: bool):
        return await self.client.aio.models.generate_content_stream(
            model=model, contents=self._contents(question), config=self._config(model, cached))

    async def stream(self, question: str) -> AsyncIterator[str]:
        """Entrega fragmentos de texto de la respuesta a medida que llegan.

        Si el modelo ligero o la caché fallan antes del primer fragmento (error, cuota o silencio),
        se reintenta una vez con el otro modelo (o el mismo) y el prompt completo.
        """
        model = self.model_for(question)
        # Respaldo: el otro modelo configurado; si solo hay uno, un segundo intento con el mismo.
        other = (self.model if model == self.lite_model else self.lite_model) or model
        plans = (model, other)
        if model != other and self._paused.get(model, 0) > time.monotonic():
            plans = (other, model)  # el modelo elegido falló hace poco: se prueba primero el otro
        for attempt, chosen in enumerate(plans):
            cached = chosen in self._caches
            self.last_usage = {"model": chosen, "cached": cached}
            try:
                chunks, chunk = await asyncio.wait_for(self._open(chosen, question, cached), FIRST_CHUNK_TIMEOUT)
            except (Exception, asyncio.TimeoutError) as error:
                if cached:
                    self._caches.pop(chosen, None)
                self._paused[chosen] = time.monotonic() + MODEL_PAUSE_SECONDS
                if attempt == len(plans) - 1:
                    raise
                logger.info("Academic text retry after %s on %s", type(error).__name__, chosen)
                continue
            while chunk is not None:
                self._note_usage(chunk)
                if chunk.text:
                    yield chunk.text
                chunk = await anext(chunks, None)
            break
        self._warm_cache(chosen)

    def _note_usage(self, chunk) -> None:
        usage = getattr(chunk, "usage_metadata", None)
        if usage:
            self.last_usage.update(
                prompt=usage.prompt_token_count, output=usage.candidates_token_count,
                thoughts=usage.thoughts_token_count, cachedTokens=usage.cached_content_token_count)

    def remember(self, question: str, answer: str) -> None:
        self.history = (self.history + [(question[:HISTORY_TURN_CHARS], answer[:HISTORY_TURN_CHARS])])[-HISTORY_TURNS:]

    async def close(self) -> None:
        self.history.clear()
        for task in self._cache_tasks.values():
            task.cancel()
        for name in list(self._caches.values()):
            try:
                await asyncio.wait_for(self.client.aio.caches.delete(name=name), timeout=2)
            except Exception:
                pass
        self._caches.clear()
        await self.client.aio.aclose()
