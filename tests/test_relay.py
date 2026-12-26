import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.live_tracking import RelayUnavailable, stream_error
from backend.main import create_app


class RelayTests(unittest.TestCase):
    def test_http_and_stream_errors(self):
        error = stream_error('{"status":502,"error":"Valve relay never started this broadcast"}')
        self.assertIsInstance(error, RelayUnavailable)
        self.assertNotIn("{", str(error))
        self.assertIsInstance(stream_error("Broadcast has not started yet", 502), RelayUnavailable)
        self.assertNotIsInstance(stream_error("busy", 429), RelayUnavailable)
        self.assertNotIsInstance(stream_error("gateway timeout", 502), RelayUnavailable)

    def test_one_lookup_no_live_claim_or_foreign_roster(self):
        async def broken(match_id):
            raise stream_error('{"status":502,"error":"Broadcast has not started yet"}')
            yield

        for listed in (True, False):
            api = AsyncMock()
            api.fetch_active_matches.return_value = [{
                "match_id": 123 if listed else 456,
                "players": [{"account_id": 42, "hero_id": 3, "team": 0},
                            {"account_id": 43, "hero_id": 3, "team": 2}]}]
            api.fetch_personas.return_value = {42: "Example"}
            with tempfile.TemporaryDirectory() as tmp, patch("backend.main.stream_live_table", broken):
                with TestClient(create_app(Path(tmp) / "test.db", api)) as c, c.websocket_connect("/ws/live") as ws:
                    ws.receive_json()
                    c.post("/api/live/connect", json={"match_id": 123, "enemy_team": 0})
                    self.assertEqual(ws.receive_json()["connection_status"], "connecting")
                    self.assertIn("Checking", ws.receive_json()["source_note"])
                    result = ws.receive_json()
                    self.assertEqual(result["connection_status"], "relay_unavailable")
                    self.assertTrue(result["stale"])
                    self.assertFalse(result["connected"])
                    self.assertFalse(result["analysis"]["recommendations"])
                    self.assertEqual(result["players_count"], int(listed))
                    if listed:
                        self.assertEqual(result["source"], "watch_snapshot")
                        self.assertEqual(result["enemy_players"][0]["hero_name"], "Vindicta")
                        self.assertEqual(result["players"][0]["player_name"], "Example")
                    else:
                        self.assertIn("No public roster", result["source_note"])
                    api.fetch_active_matches.assert_awaited_once()
                    c.delete("/api/live")
                    self.assertFalse(ws.receive_json()["players"])
