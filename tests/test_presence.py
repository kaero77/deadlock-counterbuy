import asyncio
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.main import create_app


class PresenceTests(unittest.TestCase):
    @contextmanager
    def watcher(self, send):
        loop = asyncio.get_running_loop()
        self.signal = lambda value: loop.call_soon_threadsafe(send, value)
        send(False)
        yield

    def test_discovery_wakes_on_launch_and_pauses_on_exit(self):
        searched = Event()

        async def search(account_id):
            searched.set()
            return []

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.watch_deadlock", self.watcher):
            api = AsyncMock()
            api.fetch_active_matches.side_effect = search
            with TestClient(create_app(Path(tmp) / "db", api)) as client:
                self.assertIs(client.get("/api/live").json()["game_running"], False)
                client.post("/api/live/settings", json={"auto_detect": True, "account_id": 42})
                self.assertEqual(client.get("/api/live").json()["connection_status"], "auto_detection_game_closed")
                api.fetch_active_matches.assert_not_called()
                self.signal(True)
                self.assertTrue(searched.wait(2))
                self.assertTrue(client.get("/api/live").json()["game_running"])
                self.signal(False)
                self.assertFalse(client.get("/api/live").json()["game_running"])
                self.assertEqual(client.get("/api/live").json()["connection_status"], "auto_detection_game_closed")
                api.fetch_active_matches.assert_awaited_once_with(account_id=42)

    def test_manual_broadcast_independent_of_launch(self):
        async def stream(match_id):
            yield {"m_unEconAccountID": 42, "m_iTeamNum": 2, "m_PlayerDataGlobal__m_nHeroID": 3}
            await asyncio.Event().wait()

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.watch_deadlock", self.watcher), \
                patch("backend.main.stream_live_table", stream):
            with TestClient(create_app(Path(tmp) / "db")) as client:
                client.post("/api/live/settings", json={"account_id": 42})
                with client.websocket_connect("/ws/live") as ws:
                    self.assertTrue(ws.receive_json()["account_saved"])
                    client.post("/api/live/connect", json={"match_id": 123})
                    self.assertEqual(ws.receive_json()["connection_status"], "connecting")
                    delta = ws.receive_json()["delta"]
                    self.assertTrue(delta["players"][0]["is_local"])
                    self.assertEqual(delta["connection_status"], "in_match")
                    self.signal(True)
                    self.assertEqual(ws.receive_json()["delta"], {"game_running": True})

    def test_auto_connect_and_name_for_one_person_lobby(self):
        async def stream(match_id):
            self.assertEqual(match_id, 111)
            yield {"m_unEconAccountID": 42, "m_iTeamNum": 2, "m_PlayerDataGlobal__m_nHeroID": 3}
            await asyncio.Event().wait()

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.watch_deadlock", self.watcher), \
                patch("backend.main.stream_live_table", stream):
            api = AsyncMock()
            api.fetch_active_matches.return_value = [
                {"match_id": 222, "players": [{"account_id": 77}]},
                {"match_id": 111, "players": [{"account_id": 42}]}]
            api.fetch_personas.return_value = {42: "Solo"}
            with TestClient(create_app(Path(tmp) / "db", api)) as client:
                client.post("/api/live/settings", json={"account_id": 42, "auto_detect": True})
                self.signal(True)
                import time
                end = time.monotonic() + 4
                while time.monotonic() < end:
                    data = client.get("/api/live").json()
                    if data["players"] and data["players"][0].get("player_name"):
                        break
                    time.sleep(0.05)
                self.assertTrue(data["auto_detect"])
                self.assertEqual(data["match_id"], 111)
                self.assertEqual(data["players_count"], 1)
                self.assertTrue(data["players"][0]["is_local"])
                self.assertEqual(data["players"][0]["player_name"], "Solo")
                api.fetch_personas.assert_awaited_once()
