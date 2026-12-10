"""Lectura en voz alta con un modelo TTS de Gemini: texto literal -> PCM, sin conexión Live.

API usada: `client.aio.models.generate_content_stream` con `response_modalities=["AUDIO"]` y
`SpeechConfig(voice_config=VoiceConfig(prebuilt_voice_config=PrebuiltVoiceConfig(voice_name=...)))`.
Con streaming los modelos `gemini-3.8-*-tts` devuelven PCM crudo `audio/l16; rate=24000; channels=1`
(16 bits little-endian, mono): exactamente el formato que el cliente reproduce (24 kHz).
El ritmo se pide con un prefijo "Say slowly and clearly: " (estilo documentado); sin prefijo, ritmo natural.
"""
import asyncio
import logging
from collections.abc import AsyncIterator

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

DEFAULT_TTS_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_TTS_VOICE = "Zephyr"
TTS_PACE_STYLE = {"slow": "Say slowly and clearly: ", "normal": "", "fast": "Say quickly and clearly: "}
PCM_RATE = 24000
PCM_FRAME = 2  # bytes por muestra (16 bits, mono)


class _Prefetched:
    """Síntesis anticipada de un fragmento: guarda los chunks hasta que la lectura real los pida."""

    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()
        self.task: asyncio.Task | None = None


class ReadSpeaker:
    """Un cliente genai por socket; sintetiza el fragmento pedido y opcionalmente el siguiente."""

    def __init__(self, api_key: str, model: str = DEFAULT_TTS_MODEL, voice: str = DEFAULT_TTS_VOICE, client=None):
        self.client = client or genai.Client(api_key=api_key)
        self.model = model
        self.voice = voice or DEFAULT_TTS_VOICE
        self._ahead: tuple[tuple[str, str], _Prefetched] | None = None

    def _config(self) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.voice))),
        )

    async def _synthesize(self, fragment: str, pace: str) -> AsyncIterator[bytes]:
        carry = b""
        async for chunk in await self.client.aio.models.generate_content_stream(
                model=self.model, contents=TTS_PACE_STYLE[pace] + fragment, config=self._config()):
            for candidate in chunk.candidates or []:
                for part in (candidate.content.parts if candidate.content else None) or []:
                    data = part.inline_data.data if part.inline_data else None
                    if not data:
                        continue
                    data = carry + data
                    keep = len(data) % PCM_FRAME  # nunca se parte una muestra de 16 bits entre chunks
                    carry = data[len(data) - keep:] if keep else b""
                    if len(data) - keep:
                        yield data[:len(data) - keep]

    async def _fill(self, fragment: str, pace: str, ahead: _Prefetched) -> None:
        try:
            async for pcm in self._synthesize(fragment, pace):
                ahead.queue.put_nowait(pcm)
            ahead.queue.put_nowait(None)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.info("Academic read prefetch failed: %s", type(error).__name__)
            ahead.queue.put_nowait(error)

    def prefetch(self, fragment: str, pace: str) -> None:
        """Empieza a sintetizar el siguiente fragmento; solo se conserva uno por delante."""
        key = (fragment, pace)
        if self._ahead and self._ahead[0] == key:
            return
        self.drop_prefetch()
        ahead = _Prefetched()
        ahead.task = asyncio.create_task(self._fill(fragment, pace, ahead))
        self._ahead = (key, ahead)

    def drop_prefetch(self) -> None:
        if self._ahead and self._ahead[1].task:
            self._ahead[1].task.cancel()
        self._ahead = None

    async def stream(self, fragment: str, pace: str) -> AsyncIterator[bytes]:
        """PCM 24 kHz 16 bits mono; usa la síntesis anticipada si coincide con el fragmento pedido."""
        if self._ahead and self._ahead[0] == (fragment, pace):
            ahead = self._ahead[1]
            self._ahead = None
            played = False
            while True:
                item = await ahead.queue.get()
                if item is None:
                    return
                if isinstance(item, Exception):
                    if played:
                        raise item
                    break  # la síntesis anticipada falló antes de dar audio: se sintetiza de nuevo
                played = True
                yield item
        self.drop_prefetch()
        async for pcm in self._synthesize(fragment, pace):
            yield pcm

    async def close(self) -> None:
        self.drop_prefetch()
        await self.client.aio.aclose()
