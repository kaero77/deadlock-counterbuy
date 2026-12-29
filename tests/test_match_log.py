import asyncio
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.match_log import LobbyTail


class LogTests(unittest.TestCase):
    def test_partial_old_duplicate_chat_and_reset(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "console.log"
            path.write_bytes(b"Lobby 92 for Match 555 created\n")
            tail = LobbyTail(path)
            self.assertIsNone(tail.read())
            with path.open("ab") as out:
                out.write(b"[Chat] Lobby 12 for Match 999 created\n[GC] Lobby 55 for Mat")
                out.flush()
                self.assertIsNone(tail.read())
                out.write(b"ch 123 created\r\n")
                out.flush()
                self.assertEqual(tail.read(), 123)
                out.write(b"Lobby 55 for Match 123 created\n")
                out.flush()
                self.assertIsNone(tail.read())
            path.write_bytes(b"Lobby 56 for Match 124 created\n")
            self.assertEqual(tail.read(), 124)

    @unittest.skipUnless(sys.platform == "win32", "Windows file notifications")
    def test_unlisted_match_from_real_windows_notification(self):
        @contextmanager
        def running(send):
            send(True)
            yield

        searched, started = Event(), Event()
        requested = []

        async def search(account_id):
            searched.set()
            return []

        async def stream(match_id):
            requested.append(match_id)
            started.set()
            await asyncio.Event().wait()
            yield

        api = AsyncMock()
        api.fetch_active_matches.side_effect = search
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "console.log"
            with patch("backend.match_log.game_log", return_value=path), \
                    patch("backend.main.watch_deadlock", running), \
                    patch("backend.main.stream_live_table", stream), \
                    TestClient(create_app(Path(folder) / "db", api)) as client:
                client.post("/api/live/settings", json={"auto_detect": True, "account_id": 10})
                self.assertTrue(searched.wait(2))
                path.write_bytes(b"[GC] Lobby 123456789 for Match 7654321 created\n")
                self.assertTrue(started.wait(3))
                state = client.get("/api/live").json()
                self.assertTrue(state["local_log"])
                self.assertEqual(state["match_id"], 7654321)
                self.assertFalse(state["connected"])
                client.delete("/api/live")
                self.assertFalse(client.get("/api/live").json()["log_ready"])
                self.assertEqual(requested, [7654321])
