"""Un fallo de conexión debe quedar en logs con traceback, no tragado."""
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


class FailingLive:
    def __init__(self, **kwargs):
        pass

    async def connect(self, **kwargs):
        raise RuntimeError("boom-live-connect")

    async def close(self):
        pass


class SocketLoggingTest(unittest.TestCase):
    def test_connection_failure_logs_traceback_and_stage(self):
        async def gateway(path, payload):
            return CONTEXT if path == "/internal/session" else {"id": "dummy-lease"}

        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {"ACADEMIC_ORIGIN": ORIGIN, "GEMINI_API_KEY": "dummy"}))
            stack.enter_context(patch("academic.socket.gateway_call", side_effect=gateway))
            stack.enter_context(patch("academic.socket.lesson_source", return_value="Fuente"))
            stack.enter_context(patch("academic.socket.GeminiLiveClient", return_value=FailingLive()))
            with self.assertLogs("academic.socket", level="ERROR") as logs:
                with TestClient(app).websocket_connect("/academic/ws/voice?view=" + view_key(CONTEXT),
                        headers={"origin": ORIGIN, "cookie": COOKIE_HEADER}) as ws:
                    # Live es perezoso: el fallo llega al empezar voz.
                    self.assertEqual(ws.receive_json(), {"type": "session_ready"})
                    ws.send_json({"type": "audio", "data": "AAE="})
                    event = ws.receive_json()
        self.assertEqual(event["type"], "error")
        self.assertIn("MODEL_UNAVAILABLE", event["message"])
        record = logs.records[0]
        self.assertIn("MODEL_UNAVAILABLE", record.getMessage())
        self.assertIn("boom-live-connect", str(record.exc_info[1]))


if __name__ == "__main__":
    unittest.main()
