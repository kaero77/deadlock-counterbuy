import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from backend.deadlock_client import DeadlockAPIClient

from fastapi.testclient import TestClient

from backend.live_tracking import RelayUnavailable, stream_error
from backend.main import create_app


class RelayTests(unittest.TestCase):
    def test_party_id_preserves_64_bit_precision_and_does_not_start_stream(self):
        def lookup(request):
            if request.url.path.endswith("/custom/9007199254740993/match-id"):
                return httpx.Response(200, json={"match_id": 123456})
            return httpx.Response(200, json={"match_id": 0})

        api = DeadlockAPIClient(transport=httpx.MockTransport(lookup), max_retries=0)
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / "db", api)) as c:
            url = "/api/live/custom-match?party_id="
            self.assertEqual(c.get(url + "9007199254740993").json(), {"match_id": 123456})
            self.assertEqual(c.get(url + "52").status_code, 404)
            self.assertEqual(c.get(url + "0").status_code, 422)
            self.assertEqual(c.get(url + "9223372036854775808").status_code, 422)
            self.assertFalse(c.get("/api/live").json()["connected"])

    def test_manual_account_and_pending_relay(self):
        async def pending(match_id):
            yield {"relay_status": "waiting"}
            yield {"m_unEconAccountID": 42, "m_iTeamNum": 2, "m_PlayerDataGlobal__m_nHeroID": 3}
            import asyncio
            await asyncio.Event().wait()

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.stream_live_table", pending):
            db = Path(tmp) / "test.db"
            with TestClient(create_app(db)) as c, c.websocket_connect("/ws/live") as ws:
                self.assertFalse(ws.receive_json()["account_saved"])
                c.post("/api/live/connect", json={"match_id": 123, "account_id": 42})
                self.assertTrue(ws.receive_json()["account_saved"])
                self.assertTrue(ws.receive_json()["delta"]["waiting_for_relay"])
                live = ws.receive_json()["delta"]
                self.assertFalse(live["waiting_for_relay"])
                self.assertTrue(live["players"][0]["is_local"])
                self.assertEqual(live["enemy_team"], 1)
            with TestClient(create_app(db)) as c:
                self.assertEqual(c.get("/api/live/settings").json()["account_id"], 42)
                self.assertFalse(c.get("/api/live/settings").json()["auto_detect"])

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
