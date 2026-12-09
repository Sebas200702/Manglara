"""Lectura en voz alta: validación contra la fuente de sesión y contadores intactos."""
import os
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fastapi.testclient import TestClient
from academic_app import app
from academic.read_aloud import ReadRejected, read_instruction, normalize
from academic.view_context import view_key
from test_access import CONTEXT, ORIGIN, COOKIE_HEADER
from test_socket_usage import FakeLive

SOURCE = "Primer párrafo de la lección.\n\n  Segundo   párrafo con   espacios."
PARAGRAPH = "Segundo párrafo con espacios."


def run_session(messages):
    """Envía mensajes y devuelve (respuestas del socket, liberación, turnos enviados al modelo)."""
    live = FakeLive()
    turns = []
    original = live.send_text_turn

    async def record(text):
        turns.append(text)
        await original(text)

    live.send_text_turn = record

    async def gateway(path, payload):
        return CONTEXT if path == "/internal/session" else {"id": "dummy-lease"}

    replies = []
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"ACADEMIC_ORIGIN": ORIGIN, "GEMINI_API_KEY": "dummy",
            "ACADEMIC_RESPONSE_REVIEW": "false"}))
        call = stack.enter_context(patch("academic.socket.gateway_call", side_effect=gateway))
        stack.enter_context(patch("academic.socket.lesson_source", return_value=SOURCE))
        stack.enter_context(patch("academic.socket.GeminiLiveClient", return_value=live))
        with TestClient(app).websocket_connect("/academic/ws/voice?view=" + view_key(CONTEXT),
                headers={"origin": ORIGIN, "cookie": COOKIE_HEADER}) as ws:
            assert ws.receive_json() == {"type": "session_ready"}
            for message in messages:
                ws.send_json(message)
                while True:
                    reply = ws.receive_json()
                    replies.append(reply)
                    if reply["type"] in ("turn_complete", "error"):
                        break
            ws.send_json({"type": "end-of-test"})
            assert ws.receive_json()["type"] == "error"
            assert ws.receive()["type"] == "websocket.close"
    release = [c.args[1] for c in call.call_args_list if c.args[0] == "/internal/call/release"][0]
    return replies, release, turns


def read(text, pace="normal"):
    return {"type": "read", "text": text, "pace": pace}


class ReadInstructionTest(unittest.TestCase):
    def test_contained_text_is_accepted_with_whitespace_normalized(self):
        instruction = read_instruction("Segundo\n  párrafo   con espacios.", "slow", normalize(SOURCE))
        self.assertIn(PARAGRAPH, instruction)
        self.assertIn("palabra por palabra", instruction)
        self.assertIn("90 palabras", instruction)

    def test_rejects_foreign_empty_long_and_bad_pace(self):
        source = normalize(SOURCE)
        for text, pace in (("Texto ajeno a la fuente", "normal"), ("   ", "normal"), ("x" * 1501, "normal"),
                           (PARAGRAPH, "turbo"), (PARAGRAPH, None), (None, "normal"), (5, "normal")):
            with self.assertRaises(ReadRejected):
                read_instruction(text, pace, source)

    def test_accepts_longest_allowed_fragment(self):
        source = normalize("a" * 1500)
        self.assertIn("a" * 1500, read_instruction("a" * 1500, "fast", source))


class ReadSocketTest(unittest.TestCase):
    def test_valid_read_sends_verbatim_instruction_and_completes(self):
        replies, _, turns = run_session([read(PARAGRAPH, "fast")])
        self.assertEqual(replies[-1], {"type": "turn_complete"})
        self.assertEqual(len(turns), 1)
        self.assertIn(PARAGRAPH, turns[0])

    def test_foreign_text_gets_read_error_and_connection_stays_usable(self):
        replies, _, turns = run_session([read("Texto ajeno"), read("x" * 1501), read(PARAGRAPH, "otro"),
                                         {"type": "text", "data": "¿Y ahora?"}])
        errors = [r for r in replies if r["type"] == "error"]
        self.assertEqual([e["message"] for e in errors], ["ACADEMIC_READ_INVALID"] * 3)
        self.assertEqual(turns, ["¿Y ahora?"])
        self.assertEqual(replies[-1], {"type": "turn_complete"})

    def test_read_turns_do_not_count_questions_or_answers_but_keep_audio(self):
        _, release, _ = run_session([read(PARAGRAPH)])
        usage = release["usage"]
        self.assertEqual((usage["questions"], usage["answers"]), (0, 0))
        self.assertEqual(usage["inputCharacters"], 0)
        self.assertGreater(usage["audioOutputSeconds"], 0)
        self.assertGreaterEqual(usage["durationSeconds"], 0)

    def test_questions_around_reads_still_count(self):
        _, release, _ = run_session([{"type": "text", "data": "Hola"}, read(PARAGRAPH), {"type": "text", "data": "Otra"}])
        self.assertEqual((release["usage"]["questions"], release["usage"]["answers"]), (2, 2))


if __name__ == "__main__":
    unittest.main()
