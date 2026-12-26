import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.live_tracking import inventory, player_patch
from backend.main import create_app


class BroadcastTests(unittest.TestCase):
    def test_item_encoding_and_unknown_ids(self):
        result = inventory(["f940b05500000000", 42, None], {1437614329: {"name": "Melee Lifesteal"}})
        self.assertEqual([item["name"] for item in result], ["Melee Lifesteal", "Upgrade #42"])

    def test_spectator_and_partial_rows(self):
        self.assertFalse(player_patch({"m_iTeamNum": 1, "m_PlayerDataGlobal__m_nHeroID": 16}, {}, {}))
        self.assertEqual(player_patch({"m_PlayerDataGlobal__m_iPlayerKills": 0}, {}, {}), {"kills": 0})

    def test_roster_delta_timeline_and_stop(self):
        async def broadcast(match_id):
            for i in range(12):
                yield {"m_unEconAccountID": i + 1, "entity_index": i + 1, "m_iTeamNum": 2 + i % 2,
                       "m_PlayerDataGlobal__m_nHeroID": 16, "m_PlayerDataGlobal__m_iPlayerKills": 1,
                       "m_PlayerDataGlobal__m_vecUpgrades": ["f940b05500000000"]}
            await asyncio.sleep(0.35)
            yield {"entity_index": 1, "m_PlayerDataGlobal__m_vecUpgrades": []}
            await asyncio.Event().wait()

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.stream_live_table", broadcast):
            with TestClient(create_app(Path(tmp) / "live.db")) as client, client.websocket_connect("/ws/live") as ws:
                ws.receive_json()
                self.assertEqual(client.post("/api/live/connect", json={"match_id": 5, "enemy_team": 0}).status_code, 200)
                self.assertEqual(ws.receive_json()["connection_status"], "connecting")
                first = ws.receive_json()["delta"]
                self.assertEqual(len(first["players"]), 12)
                self.assertEqual(first["players"][0]["hero_name"], "Calico")
                self.assertEqual(len(client.get("/api/live").json()["enemy_players"]), 6)
                change = ws.receive_json()
                self.assertEqual(len(change["changes"]), 1)
                self.assertEqual(change["changes"][0]["active_items"], [])
                self.assertEqual(change["delta"]["timeline"][0]["event"], "Removed Melee Lifesteal")
                client.delete("/api/live")
                stopped = ws.receive_json()
                self.assertEqual(stopped["analysis"], {})
                self.assertFalse(stopped["players"])
