"""Contadores de uso en la liberación de la llamada; sin red ni cuota IA."""
import asyncio
import base64
import json
import os
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fastapi.testclient import TestClient
from academic_app import app
from academic.view_context import view_key
from test_access import CONTEXT, ORIGIN, COOKIE_HEADER
from text_fakes import factory

QUESTION = "Pregunta privada del estudiante sobre la lección"
SPOKEN = "Transcripción privada de la voz del estudiante"
ANSWER = "Respuesta privada del modelo"
PCM = b"\x00\x01" * 240
OUTPUT = b"\x00\x01" * 240


class FakeLive:
    """Sigue el contrato de GeminiLiveClient: callbacks de transcripción y turnos."""

    def __init__(self, **kwargs):
        self.queue = asyncio.Queue()
        self.transcript_callback = None
        self.turn_complete_callback = None
        self.interrupt_callback = None
        self.on_user_turn_complete = None

    async def connect(self, **kwargs):
        pass

    async def send_text(self, text):
        await self.queue.put("text")

    async def send_audio_pcm16_16k(self, pcm):
        await self.queue.put("voice")

    async def receive_loop(self):
        while True:
            mode = await self.queue.get()
            if mode == "voice":
                await self.transcript_callback("user", SPOKEN)
                # El cliente real avisa el turno hablado al empezar la respuesta.
                if self.on_user_turn_complete:
                    await self.on_user_turn_complete(SPOKEN)
            yield OUTPUT
            await self.transcript_callback("model", ANSWER)
            await self.turn_complete_callback()

    async def close(self):
        pass


def run_session(messages):
    """Envía mensajes, espera cada turn_complete y devuelve el payload de liberación."""
    live = FakeLive()

    async def gateway(path, payload):
        return CONTEXT if path == "/internal/session" else {"id": "dummy-lease"}

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"ACADEMIC_ORIGIN": ORIGIN, "GEMINI_API_KEY": "dummy",
            "ACADEMIC_RESPONSE_REVIEW": "false"}))
        call = stack.enter_context(patch("academic.socket.gateway_call", side_effect=gateway))
        stack.enter_context(patch("academic.socket.lesson_source", return_value="Fuente aprobada de prueba"))
        stack.enter_context(patch("academic.socket.GeminiLiveClient", return_value=live))
        stack.enter_context(patch("academic.socket.TextTutor", factory()))
        with TestClient(app).websocket_connect("/academic/ws/voice?view=" + view_key(CONTEXT),
                headers={"origin": ORIGIN, "cookie": COOKIE_HEADER}) as ws:
            assert ws.receive_json() == {"type": "session_ready"}
            for message in messages:
                ws.send_json(message)
                while ws.receive_json()["type"] != "turn_complete":
                    pass
            # Mensaje inválido: el servidor cierra por sí mismo y libera antes de cerrar el socket,
            # así la liberación ya ocurrió al recibir el cierre (sin carrera con el cliente).
            ws.send_json({"type": "end-of-test"})
            assert ws.receive_json()["type"] == "error"
            assert ws.receive()["type"] == "websocket.close"
    releases = [c.args[1] for c in call.call_args_list if c.args[0] == "/internal/call/release"]
    assert len(releases) == 1
    return releases[0]


TEXT = {"type": "text", "data": QUESTION}
AUDIO = {"type": "audio", "data": base64.b64encode(PCM).decode()}


class SocketUsageTest(unittest.TestCase):
    def test_text_message_counts_question_without_storing_text(self):
        release = run_session([TEXT])
        self.assertEqual(release["usage"]["questions"], 1)
        serialized = json.dumps(release, ensure_ascii=False)
        for private in (QUESTION, SPOKEN, ANSWER):
            self.assertNotIn(private, serialized)

    def test_completed_model_turn_counts_answer(self):
        self.assertEqual(run_session([TEXT])["usage"]["answers"], 1)
        self.assertEqual(run_session([TEXT, TEXT])["usage"]["answers"], 2)

    def test_spoken_user_turn_counts_question(self):
        usage = run_session([AUDIO])["usage"]
        self.assertEqual(usage["questions"], 1)
        self.assertEqual(usage["answers"], 1)
        mixed = run_session([AUDIO, TEXT])["usage"]
        self.assertEqual((mixed["questions"], mixed["answers"]), (2, 2))

    def test_channel_is_voice_with_microphone_and_text_otherwise(self):
        self.assertEqual(run_session([TEXT])["usage"]["channel"], "text")
        self.assertEqual(run_session([])["usage"]["channel"], "text")
        self.assertEqual(run_session([AUDIO])["usage"]["channel"], "voice")
        self.assertEqual(run_session([AUDIO, TEXT])["usage"]["channel"], "voice")

    def test_release_payload_adds_counters_and_keeps_existing_keys(self):
        usage = run_session([TEXT])["usage"]
        self.assertEqual(set(usage), {"durationSeconds", "audioInputSeconds", "audioOutputSeconds",
            "inputCharacters", "channel", "questions", "answers"})
        for key in ("questions", "answers"):
            self.assertIsInstance(usage[key], int)
            self.assertGreaterEqual(usage[key], 0)
        empty = run_session([])["usage"]
        self.assertEqual((empty["questions"], empty["answers"]), (0, 0))

    def test_existing_usage_fields_keep_previous_meaning(self):
        usage = run_session([TEXT, AUDIO])["usage"]
        self.assertEqual(usage["inputCharacters"], len(QUESTION))
        self.assertAlmostEqual(usage["audioInputSeconds"], len(PCM) / 32000)
        self.assertAlmostEqual(usage["audioOutputSeconds"], len(OUTPUT) / 48000)  # solo la voz genera audio
        self.assertGreaterEqual(usage["durationSeconds"], 0)


if __name__ == "__main__":
    unittest.main()
