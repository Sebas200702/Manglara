"""Preguntas escritas: respuesta solo texto, sin audio ni conexión Live; sin red ni cuota IA."""
import asyncio
import os
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fastapi.testclient import TestClient
from academic_app import app
from academic.text_answer import HISTORY_TURNS, TextTutor
from academic.view_context import view_key
from test_access import CONTEXT, ORIGIN, COOKIE_HEADER
from text_fakes import factory

QUESTION = "¿Qué es un manglar?"


class LiveSpy:
    created = 0

    def __init__(self, **kwargs):
        LiveSpy.created += 1

    async def connect(self, **kwargs):
        pass

    async def receive_loop(self):
        await asyncio.sleep(3600)
        yield b""

    async def send_audio_pcm16_16k(self, pcm):
        pass

    async def send_text(self, text):
        raise AssertionError("typed question reached Live")

    async def close(self):
        pass


def session(text, review=None):
    LiveSpy.created = 0

    async def gateway(path, payload):
        return CONTEXT if path == "/internal/session" else {"id": "dummy-lease"}

    stack = ExitStack()
    stack.enter_context(patch.dict(os.environ, {"ACADEMIC_ORIGIN": ORIGIN, "GEMINI_API_KEY": "dummy",
        "ACADEMIC_RESPONSE_REVIEW": "true" if review else "false"}))
    call = stack.enter_context(patch("academic.socket.gateway_call", side_effect=gateway))
    stack.enter_context(patch("academic.socket.lesson_source", return_value="Fuente aprobada de prueba"))
    stack.enter_context(patch("academic.socket.GeminiLiveClient", LiveSpy))
    stack.enter_context(patch("academic.socket.TextTutor", text))
    if review:
        stack.enter_context(patch("academic.socket.AcademicReviewer", return_value=review))
    ws = TestClient(app).websocket_connect("/academic/ws/voice?view=" + view_key(CONTEXT),
                                           headers={"origin": ORIGIN, "cookie": COOKIE_HEADER})
    return stack, call, ws


def until(ws, *kinds):
    events = []
    while True:
        events.append(ws.receive_json())
        if events[-1]["type"] in kinds:
            return events


def usage_of(call):
    return [c.args[1] for c in call.call_args_list if c.args[0] == "/internal/call/release"][0]["usage"]


def reviewer(approved=True):
    return type("R", (), {"review": AsyncMock(return_value=approved), "close": AsyncMock()})()


class TextAnswerSocketTest(unittest.TestCase):
    def test_streams_text_chunks_without_audio_or_live_connection(self):
        text = factory(chunks=("Un manglar ", "es un ", "bosque de marea."))
        stack, call, ws = session(text)
        with stack, ws as ws:
            self.assertEqual(ws.receive_json(), {"type": "session_ready"})
            ws.send_json({"type": "text", "data": QUESTION})
            events = until(ws, "turn_complete", "error")
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        self.assertEqual(events, [
            {"type": "transcript", "role": "model", "text": "Un manglar "},
            {"type": "transcript", "role": "model", "text": "es un "},
            {"type": "transcript", "role": "model", "text": "bosque de marea."},
            {"type": "turn_complete"}])
        self.assertEqual(LiveSpy.created, 0)
        usage = usage_of(call)
        self.assertEqual((usage["questions"], usage["answers"], usage["inputCharacters"], usage["channel"]),
                         (1, 1, len(QUESTION), "text"))
        self.assertEqual(usage["audioOutputSeconds"], 0)
        self.assertEqual(text.holder["tutor"].history, [(QUESTION, "Un manglar es un bosque de marea.")])
        self.assertTrue(text.holder["tutor"].closed)

    def test_model_and_prompt_come_from_env_and_academic_prompt(self):
        text = factory()
        stack, call, ws = session(text)
        with stack, patch.dict(os.environ, {"GEMINI_TEXT_MODEL": "modelo-texto-x"}), ws as ws:
            ws.receive_json()
            ws.send_json({"type": "text", "data": QUESTION})
            until(ws, "turn_complete")
        api_key, model, prompt = text.holder["tutor"].args
        self.assertEqual((api_key, model), ("dummy", "modelo-texto-x"))
        self.assertIn("FUENTE APROBADA", prompt)

    def test_failure_notifies_and_keeps_session_without_counting_answer(self):
        text = factory(fail=True)
        stack, call, ws = session(text)
        with stack, ws as ws:
            ws.receive_json()
            ws.send_json({"type": "text", "data": QUESTION})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "error", "message": "ACADEMIC_TEXT_FAILED"})
            text.holder["tutor"].fail = False
            ws.send_json({"type": "text", "data": "Otra"})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        usage = usage_of(call)
        self.assertEqual((usage["questions"], usage["answers"]), (2, 1))

    def test_second_question_while_streaming_is_busy_not_fatal(self):
        text = factory(hold=lambda q: q == QUESTION)
        stack, call, ws = session(text)
        with stack, ws as ws:
            ws.receive_json()
            ws.send_json({"type": "text", "data": QUESTION})
            ws.send_json({"type": "text", "data": "Otra"})
            self.assertEqual(ws.receive_json(), {"type": "error", "message": "ACADEMIC_TURN_BUSY"})
            text.holder["tutor"].release.set()
            self.assertEqual(until(ws, "turn_complete")[-1], {"type": "turn_complete"})
        self.assertEqual(text.holder["tutor"].questions, [QUESTION])

    def test_text_limits_keep_previous_rules(self):
        stack, call, ws = session(factory())
        with stack, ws as ws:
            ws.receive_json()
            ws.send_json({"type": "text", "data": "x" * 4001})
            self.assertEqual(ws.receive_json()["type"], "error")

    def test_review_on_sends_full_reviewed_text_once(self):
        text, review = factory(chunks=("Primera ", "parte")), reviewer(True)
        stack, call, ws = session(text, review)
        with stack, ws as ws:
            ws.receive_json()
            ws.send_json({"type": "text", "data": QUESTION})
            events = until(ws, "turn_complete", "error")
            ws.send_json({"type": "end-of-test"})
            until(ws, "error")
        self.assertEqual(events, [{"type": "transcript", "role": "model", "text": "Primera parte"}, {"type": "turn_complete"}])
        args = review.review.await_args.args
        self.assertEqual((args[0], args[1], args[3]), (QUESTION, "Primera parte", None))
        self.assertEqual(usage_of(call)["answers"], 1)

    def test_review_denial_sends_nothing_and_keeps_session(self):
        text, review = factory(), reviewer(False)
        stack, call, ws = session(text, review)
        with stack, ws as ws:
            ws.receive_json()
            ws.send_json({"type": "text", "data": QUESTION})
            events = until(ws, "turn_complete", "error")
            ws.send_json({"type": "ping"})
            ws.send_json({"type": "end-of-test"})
            tail = until(ws, "error")
        self.assertEqual(events, [{"type": "error", "message": "ACADEMIC_TEXT_BLOCKED"}])
        self.assertEqual(tail[-1]["type"], "error")
        self.assertEqual(usage_of(call)["answers"], 0)
        self.assertEqual(text.holder["tutor"].history, [])

    def test_voice_connects_live_lazily_and_typed_question_during_call_stays_text(self):
        text = factory()
        stack, call, ws = session(text)
        with stack, ws as ws:
            ws.receive_json()
            self.assertEqual(LiveSpy.created, 0)
            ws.send_json({"type": "audio", "data": "AAE="})
            ws.send_json({"type": "text", "data": QUESTION})
            self.assertEqual(until(ws, "turn_complete", "error")[-1], {"type": "turn_complete"})
        self.assertEqual(LiveSpy.created, 1)
        self.assertEqual(usage_of(call)["channel"], "voice")


class TextTutorTest(unittest.TestCase):
    def tutor(self, chunks):
        async def fake_stream(**kwargs):
            fake_stream.calls.append(kwargs)

            async def gen():
                for chunk in chunks:
                    yield MagicMock(text=chunk)
            return gen()
        fake_stream.calls = []
        client = MagicMock()
        client.aio.models.generate_content_stream = fake_stream
        client.aio.aclose = AsyncMock()
        return TextTutor("k", "modelo-x", "PROMPT", client=client), fake_stream

    def test_streams_text_with_system_prompt_and_model(self):
        tutor, stream = self.tutor(["a", "", "b"])

        async def run():
            return [piece async for piece in tutor.stream("hola")]
        self.assertEqual(asyncio.run(run()), ["a", "b"])
        call = stream.calls[0]
        self.assertEqual(call["model"], "modelo-x")
        self.assertEqual(call["config"].system_instruction, "PROMPT")
        self.assertEqual([c.role for c in call["contents"]], ["user"])

    def test_history_is_bounded_in_turns_and_characters(self):
        tutor, stream = self.tutor(["ok"])
        for index in range(HISTORY_TURNS + 3):
            tutor.remember(f"q{index}", "a" * 5000)
        self.assertEqual(len(tutor.history), HISTORY_TURNS)
        self.assertEqual(len(tutor.history[0][1]), 2000)

        async def run():
            return [piece async for piece in tutor.stream("nueva")]
        asyncio.run(run())
        contents = stream.calls[0]["contents"]
        self.assertEqual(contents[-1].parts[0].text, "nueva")
        self.assertLessEqual(sum(len(c.parts[0].text) for c in contents[:-1]), 12000)
        self.assertEqual(contents[0].role, "user")
        self.assertEqual(contents[1].role, "model")


if __name__ == "__main__":
    unittest.main()
