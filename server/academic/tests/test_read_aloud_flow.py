"""Lectura en voz alta con OutputGate activo y exclusión mutua lectura/pregunta; sin red ni cuota IA."""
import asyncio
import os
import sys
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fastapi.testclient import TestClient
from academic_app import app
from academic.output_gate import OutputGate, PolicyStop, READ_PCM_LIMIT, TURN_PCM_LIMIT
from academic.view_context import view_key
from test_access import CONTEXT, ORIGIN, COOKIE_HEADER
from text_fakes import factory

LONG = ("Palabra de la lección sobre el manglar. " * 38)[:1500].strip()
SOURCE = "Intro corta.\n\n" + LONG
BIG_PCM = b"\x00\x01" * 1_500_000  # 3_000_000 B > límite de un turno normal (2_880_000 B)
SMALL_PCM = b"\x00\x01" * 240


class FlowLive:
    """Responde cada turno; los de lectura/pregunta marcados se retienen hasta `release`."""

    def __init__(self, hold=lambda text: False):
        self.queue = asyncio.Queue()
        self.release = threading.Event()
        self.hold = hold
        self.turns = []
        self.on_user_turn_complete = None

    async def connect(self, **kwargs):
        pass

    async def send_text(self, text):
        self.turns.append(text)
        await self.queue.put(text)

    async def send_audio_pcm16_16k(self, pcm):
        pass

    async def receive_loop(self):
        while True:
            text = await self.queue.get()
            while self.hold(text) and not self.release.is_set():
                await asyncio.sleep(0.01)
            pcm = BIG_PCM if text.startswith("Lee en voz alta") else SMALL_PCM
            for offset in range(0, len(pcm), 24000):
                yield pcm[offset:offset + 24000]
            await self.transcript_callback("model", LONG if text.startswith("Lee en voz alta") else "Respuesta")
            await self.turn_complete_callback()

    async def close(self):
        pass


def session(live, review=False, reviewer=None, text=None):
    async def gateway(path, payload):
        return CONTEXT if path == "/internal/session" else {"id": "dummy-lease"}

    stack = ExitStack()
    stack.enter_context(patch.dict(os.environ, {"ACADEMIC_ORIGIN": ORIGIN, "GEMINI_API_KEY": "dummy",
        "ACADEMIC_RESPONSE_REVIEW": "true" if review else "false", "ACADEMIC_READ_ENGINE": "live"}))
    call = stack.enter_context(patch("academic.socket.gateway_call", side_effect=gateway))
    stack.enter_context(patch("academic.socket.lesson_source", return_value=SOURCE))
    stack.enter_context(patch("academic.socket.GeminiLiveClient", return_value=live))
    stack.enter_context(patch("academic.socket.TextTutor", text or factory()))
    if reviewer:
        stack.enter_context(patch("academic.socket.AcademicReviewer", return_value=reviewer))
    ws = TestClient(app).websocket_connect("/academic/ws/voice?view=" + view_key(CONTEXT),
                                           headers={"origin": ORIGIN, "cookie": COOKIE_HEADER})
    return stack, call, ws


def until(ws, *kinds):
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] in kinds:
            return events


def release_usage(call):
    return [c.args[1] for c in call.call_args_list if c.args[0] == "/internal/call/release"][0]["usage"]


READ = {"type": "read", "text": LONG, "pace": "slow"}


class ReadWithGateTest(unittest.TestCase):
    def reviewer(self):
        reviewer = type("FakeReviewer", (), {})()
        reviewer.review = AsyncMock(return_value=True)
        reviewer.close = AsyncMock()
        return reviewer

    def test_long_slow_read_completes_without_reviewer_but_questions_are_reviewed(self):
        live, reviewer = FlowLive(), self.reviewer()
        stack, call, ws = session(live, review=True, reviewer=reviewer)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json(READ)
            events = until(ws, "turn_complete", "error")
            self.assertEqual(events[-1], {"type": "turn_complete"})
            self.assertGreater(sum(len(e["data"]) for e in events if e["type"] == "audio"), 3_000_000)
            reviewer.review.assert_not_awaited()
            ws.send_json({"type": "text", "data": "¿Qué es un manglar?"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            reviewer.review.assert_awaited_once()
            self.assertIn("¿Qué es", reviewer.review.await_args.args[0])
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        usage = release_usage(call)
        self.assertEqual((usage["questions"], usage["answers"]), (1, 1))

    def test_normal_turn_still_stops_when_over_normal_pcm_limit(self):
        async def run():
            gate = OutputGate(AsyncMock(return_value=True), AsyncMock())
            gate.begin_text("Hola")
            with self.assertRaisesRegex(PolicyStop, "TURN_LIMIT"):
                for _ in range(TURN_PCM_LIMIT // 24000 + 2):
                    await gate.audio(b"\x00\x01" * 12000)
            gate = OutputGate(AsyncMock(return_value=True), AsyncMock())
            gate.begin_read("Lee en voz alta ...")
            for _ in range(TURN_PCM_LIMIT // 24000 + 2):
                await gate.audio(b"\x00\x01" * 12000)
            self.assertGreater(READ_PCM_LIMIT, TURN_PCM_LIMIT)
        asyncio.run(run())

    def test_read_deadline_is_longer_than_normal_deadline(self):
        gate = OutputGate(AsyncMock(), AsyncMock())
        gate.begin_text("Hola")
        gate.started -= 100
        with self.assertRaisesRegex(PolicyStop, "TURN_TIMEOUT"):
            gate.check_deadline()
        gate = OutputGate(AsyncMock(), AsyncMock())
        gate.begin_read("Lee en voz alta ...")
        gate.started -= 200
        gate.check_deadline()
        gate.started -= 100
        with self.assertRaisesRegex(PolicyStop, "TURN_TIMEOUT"):
            gate.check_deadline()


class SingleFlightTest(unittest.TestCase):
    def test_text_during_pending_read_is_rejected_without_closing_or_skewing_counters(self):
        live = FlowLive(hold=lambda text: text.startswith("Lee en voz alta"))
        stack, call, ws = session(live)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json(READ)
            ws.send_json({"type": "text", "data": "¿Y esto?"})
            self.assertEqual(ws.receive_json(), {"type": "error", "message": "ACADEMIC_TURN_BUSY"})
            live.release.set()
            self.assertEqual(until(ws, "turn_complete")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "text", "data": "Ahora sí"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        usage = release_usage(call)
        self.assertEqual((usage["questions"], usage["answers"], usage["inputCharacters"]), (1, 1, len("Ahora sí")))
        self.assertEqual(len(live.turns), 1)  # solo la lectura entra a Live; la pregunta es de texto

    def test_read_during_outstanding_question_is_rejected_for_both_gate_modes(self):
        for review in (False, True):
            with self.subTest(review=review):
                live = FlowLive()
                text = factory(hold=lambda question: question == "Pregunta lenta")
                reviewer = type("R", (), {"review": AsyncMock(return_value=True), "close": AsyncMock()})()
                stack, call, ws = session(live, review=review, reviewer=reviewer if review else None, text=text)
                with stack, ws as ws:
                    self.assertEqual(ws.receive_json(), {"type": "session_ready"})
                    ws.send_json({"type": "text", "data": "Pregunta lenta"})
                    ws.send_json(READ)
                    self.assertEqual(until(ws, "error", "turn_complete")[-1],
                                     {"type": "error", "message": "ACADEMIC_READ_INVALID"})
                    text.holder["tutor"].release.set()
                    self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
                    ws.send_json({"type": "end-of-test"})
                    until(ws, "error")
                usage = release_usage(call)
                self.assertEqual((usage["questions"], usage["answers"]), (1, 1))
                self.assertEqual(live.turns, [])


if __name__ == "__main__":
    unittest.main()
