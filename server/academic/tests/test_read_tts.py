"""Lectura en voz alta por TTS: PCM 24 kHz en streaming, mismo protocolo, sin Live y con síntesis anticipada."""
import asyncio
import base64
import os
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fastapi.testclient import TestClient
from academic_app import app
from academic.read_tts import ReadSpeaker
from academic.view_context import view_key
from test_access import CONTEXT, ORIGIN, COOKIE_HEADER
from test_text_answer import LiveSpy, until, usage_of
from test_read_aloud_flow import FlowLive
from text_fakes import factory

SOURCE = "Primer párrafo de la lección.\n\n  Segundo   párrafo con   espacios."
FIRST, SECOND = "Primer párrafo de la lección.", "Segundo párrafo con espacios."


def audio_part(data):
    return SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type="audio/l16; rate=24000; channels=1"))


def tts_client(pieces):
    calls = []

    async def fake_stream(**kwargs):
        calls.append(kwargs)

        async def gen():
            for data in pieces:
                yield SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[audio_part(data)]))])
        return gen()
    client = MagicMock()
    client.aio.models.generate_content_stream = fake_stream
    client.aio.aclose = AsyncMock()
    return client, calls


class ReadSpeakerTest(unittest.TestCase):
    def test_request_asks_audio_with_voice_and_pace_style_and_returns_pcm(self):
        client, calls = tts_client([b"\x01\x02\x03\x04", b"\x05\x06"])
        speaker = ReadSpeaker("k", "modelo-tts", "Zephyr", client=client)

        async def run():
            return [pcm async for pcm in speaker.stream("Hola mundo", "slow")]
        self.assertEqual(asyncio.run(run()), [b"\x01\x02\x03\x04", b"\x05\x06"])
        config = calls[0]["config"]
        self.assertEqual(calls[0]["model"], "modelo-tts")
        self.assertEqual(config.response_modalities, ["AUDIO"])
        self.assertEqual(config.speech_config.voice_config.prebuilt_voice_config.voice_name, "Zephyr")
        self.assertTrue(calls[0]["contents"].endswith("Hola mundo"))
        self.assertTrue(calls[0]["contents"].startswith("Say slowly"))

    def test_normal_pace_sends_only_the_verbatim_text(self):
        client, calls = tts_client([b"\x00\x00"])

        async def run():
            return [pcm async for pcm in ReadSpeaker("k", client=client).stream("Hola mundo", "normal")]
        asyncio.run(run())
        self.assertEqual(calls[0]["contents"], "Hola mundo")

    def test_chunks_never_split_a_16_bit_sample(self):
        client, _ = tts_client([b"\x01\x02\x03", b"\x04\x05\x06\x07"])

        async def run():
            return [pcm async for pcm in ReadSpeaker("k", client=client).stream("Hola mundo", "normal")]
        pieces = asyncio.run(run())
        self.assertTrue(all(len(p) % 2 == 0 for p in pieces))
        self.assertEqual(b"".join(pieces), b"\x01\x02\x03\x04\x05\x06")

    def test_prefetched_fragment_is_synthesized_once_and_mismatch_is_dropped(self):
        client, calls = tts_client([b"\x01\x02", b"\x03\x04"])
        speaker = ReadSpeaker("k", client=client)

        async def run():
            speaker.prefetch("Siguiente párrafo", "normal")
            await asyncio.sleep(0.01)
            first = [pcm async for pcm in speaker.stream("Siguiente párrafo", "normal")]
            speaker.prefetch("Otro", "normal")
            other = [pcm async for pcm in speaker.stream("Distinto", "normal")]
            return first, other
        first, other = asyncio.run(run())
        self.assertEqual(first, [b"\x01\x02", b"\x03\x04"])
        self.assertEqual(other, [b"\x01\x02", b"\x03\x04"])
        self.assertEqual([c["contents"] for c in calls], ["Siguiente párrafo", "Distinto"])


class FakeSpeaker:
    instances = []

    def __init__(self, *args, fail=False, pieces=(b"\x01\x02" * 24000, b"\x03\x04" * 24000)):
        self.fail, self.pieces, self.streamed, self.prefetched = fail, pieces, [], []
        FakeSpeaker.instances.append(self)

    async def stream(self, fragment, pace):
        self.streamed.append((fragment, pace))
        if self.fail:
            raise RuntimeError("boom-tts")
        for pcm in self.pieces:
            yield pcm

    def prefetch(self, fragment, pace):
        self.prefetched.append((fragment, pace))

    async def close(self):
        pass


def tts_session(speaker, text=None, live=None):
    async def gateway(path, payload):
        return CONTEXT if path == "/internal/session" else {"id": "dummy-lease"}

    LiveSpy.created = 0
    stack = ExitStack()
    stack.enter_context(patch.dict(os.environ, {"ACADEMIC_ORIGIN": ORIGIN, "GEMINI_API_KEY": "dummy",
        "ACADEMIC_RESPONSE_REVIEW": "false", "ACADEMIC_READ_ENGINE": "tts"}))
    call = stack.enter_context(patch("academic.socket.gateway_call", side_effect=gateway))
    stack.enter_context(patch("academic.socket.lesson_source", return_value=SOURCE))
    stack.enter_context(patch("academic.socket.GeminiLiveClient", (lambda **k: live) if live else LiveSpy))
    stack.enter_context(patch("academic.socket.TextTutor", text or factory()))
    stack.enter_context(patch("academic.socket.ReadSpeaker", lambda *a, **k: speaker))
    ws = TestClient(app).websocket_connect("/academic/ws/voice?view=" + view_key(CONTEXT),
                                           headers={"origin": ORIGIN, "cookie": COOKIE_HEADER})
    return stack, call, ws


class ReadTtsSocketTest(unittest.TestCase):
    def test_read_streams_audio_then_turn_complete_without_opening_live(self):
        speaker = FakeSpeaker()
        stack, call, ws = tts_session(speaker)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json({"type": "read", "text": SECOND, "pace": "slow", "next": FIRST})
            events = until(ws, "turn_complete", "error")
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        self.assertEqual([e["type"] for e in events], ["transcript", "audio", "audio", "turn_complete"])
        self.assertEqual(events[0], {"type": "transcript", "role": "model", "text": SECOND})
        self.assertEqual(base64.b64decode(events[1]["data"]), b"\x01\x02" * 24000)
        self.assertEqual(speaker.streamed, [(SECOND, "slow")])
        self.assertEqual(speaker.prefetched, [(FIRST, "slow")])
        self.assertEqual(LiveSpy.created, 0)
        usage = usage_of(call)
        self.assertEqual((usage["questions"], usage["answers"]), (0, 0))
        self.assertAlmostEqual(usage["audioOutputSeconds"], 2.0)

    def test_foreign_text_is_rejected_and_invalid_next_is_ignored(self):
        speaker = FakeSpeaker()
        stack, _, ws = tts_session(speaker)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json({"type": "read", "text": "Texto ajeno", "pace": "normal"})
            self.assertEqual(ws.receive_json(), {"type": "error", "message": "ACADEMIC_READ_INVALID"})
            ws.send_json({"type": "read", "text": FIRST, "pace": "normal", "next": "Texto ajeno"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        self.assertEqual(speaker.streamed, [(FIRST, "normal")])
        self.assertEqual(speaker.prefetched, [])

    def test_synthesis_failure_falls_back_to_live_and_pauses_tts(self):
        speaker = FakeSpeaker(fail=True)
        live = FlowLive()
        stack, call, ws = tts_session(speaker, live=live)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json({"type": "read", "text": FIRST, "pace": "normal"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "read", "text": SECOND, "pace": "normal"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "text", "data": "¿Y ahora?"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        self.assertEqual(len(live.turns), 2)  # ambas lecturas por Live; la pregunta sigue siendo de texto
        self.assertEqual(speaker.streamed, [(FIRST, "normal")])  # TTS en pausa tras el primer fallo
        usage = usage_of(call)
        self.assertEqual((usage["questions"], usage["answers"]), (1, 1))

    def test_text_during_pending_read_is_busy_and_reads_count_against_budget(self):
        speaker = FakeSpeaker()
        with patch("academic.socket.READ_SESSION_BUDGET", 1):
            stack, _, ws = tts_session(speaker)
            with stack, ws as ws:
                self.assertEqual(ws.receive_json(), {"type": "session_ready"})
                ws.send_json({"type": "read", "text": FIRST, "pace": "normal"})
                until(ws, "turn_complete")
                ws.send_json({"type": "read", "text": FIRST, "pace": "normal"})
                self.assertEqual(ws.receive_json(), {"type": "error", "message": "ACADEMIC_READ_INVALID"})
                ws.send_json({"type": "end-of-test"})
                until(ws, "error")

    def test_unsynthesizable_valid_fragment_reports_unavailable_not_invalid(self):
        speaker = FakeSpeaker(fail=True)
        live = MagicMock()
        live.connect = AsyncMock(side_effect=RuntimeError("live-down"))
        stack, _, ws = tts_session(speaker, live=live)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json({"type": "read", "text": FIRST, "pace": "normal"})
            self.assertEqual(ws.receive_json(), {"type": "error", "message": "ACADEMIC_READ_UNAVAILABLE"})
            ws.send_json({"type": "read", "text": "Texto ajeno", "pace": "normal"})
            self.assertEqual(ws.receive_json(), {"type": "error", "message": "ACADEMIC_READ_INVALID"})
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")


if __name__ == "__main__":
    unittest.main()
