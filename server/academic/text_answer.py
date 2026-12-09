"""Respuestas escritas: modelo de texto con streaming, sin audio ni conexión Live.

API usada: google-genai `client.aio.models.generate_content_stream` (se espera la llamada y
se itera con `async for`), con `GenerateContentConfig(system_instruction=...)`.
"""
from collections.abc import AsyncIterator

from google import genai
from google.genai import types

DEFAULT_TEXT_MODEL = "gemini-3.5-flash"
HISTORY_TURNS = 6          # últimos turnos de texto que se reenvían al modelo
HISTORY_TURN_CHARS = 2000  # tope por pregunta/respuesta guardada
HISTORY_TOTAL_CHARS = 12000
MAX_OUTPUT_TOKENS = 1024


class TextTutor:
    """Estado efímero por socket: prompt académico e historial acotado de turnos escritos."""

    def __init__(self, api_key: str, model: str, system_prompt: str, client=None):
        self.client = client or genai.Client(api_key=api_key)
        self.model = model
        self.system_prompt = system_prompt
        self.history: list[tuple[str, str]] = []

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

    async def stream(self, question: str) -> AsyncIterator[str]:
        """Entrega fragmentos de texto de la respuesta a medida que llegan."""
        async for chunk in await self.client.aio.models.generate_content_stream(
            model=self.model,
            contents=self._contents(question),
            config=types.GenerateContentConfig(
                system_instruction=self.system_prompt,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            ),
        ):
            if chunk.text:
                yield chunk.text

    def remember(self, question: str, answer: str) -> None:
        self.history = (self.history + [(question[:HISTORY_TURN_CHARS], answer[:HISTORY_TURN_CHARS])])[-HISTORY_TURNS:]

    async def close(self) -> None:
        self.history.clear()
        await self.client.aio.aclose()
