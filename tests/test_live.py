import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.live_tracking import inventory, player_patch
from backend.main import create_app
from backend.live_advice import purchase_options, rank_enemies, score_live
from backend.seed_data import BASELINE_ITEMS


class AdviceTests(unittest.TestCase):
    def test_affordability_and_missing_wallet(self):
        ranked = [{"name": "First", "cost": 3200}, {"name": "Second", "cost": 800}]
        self.assertIsNone(purchase_options(ranked, {"active_items": []}))
        player = {"wallet": 800, "active_items": []}
        self.assertEqual(purchase_options(ranked, player)["affordable"], ranked[1])
        player["wallet"] = 799
        self.assertIsNone(purchase_options(ranked, player)["affordable"])
        self.assertEqual(purchase_options(ranked, player)["best"], ranked[0])

    def test_rank_and_exclude_owned(self):
        enemies = [{"hero_name": name, "hero_threat_tags": {"healing_sustain": score}}
                   for name, score in [("A", 1), ("B", 3)]]
        self.assertEqual(rank_enemies(enemies)[0]["hero"], "B")
        catalog = [dict(item, item_type="upgrade") for item in BASELINE_ITEMS]
        _, ranked = score_live(enemies, catalog, set(), "balanced")
        owned = ranked[0]["class_name"]
        analysis, rest = score_live(enemies, catalog, {owned}, "spirit")
        self.assertNotIn(owned, [item["class_name"] for item in rest])
        self.assertEqual(analysis["build_focus"], "spirit")


class BroadcastTests(unittest.TestCase):
    def test_personalized_advice_updates_without_rescoring_wallet(self):
        async def broadcast(match_id):
            yield {"entity_index": 1, "m_unEconAccountID": 10, "m_iTeamNum": 2,
                   "m_PlayerDataGlobal__m_nHeroID": 16, "m_PlayerDataGlobal__m_iGold": 0,
                   "m_PlayerDataGlobal__m_vecUpgrades": []}
            yield {"m_unEconAccountID": 20, "m_iTeamNum": 3, "m_PlayerDataGlobal__m_nHeroID": 16,
                   "m_PlayerDataGlobal__m_iHeroHealing": 9000}
            await asyncio.sleep(0.4)
            yield {"entity_index": 1, "m_PlayerDataGlobal__m_iGold": 10000}

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.stream_live_table", broadcast):
            with TestClient(create_app(Path(tmp) / "live.db")) as client, client.websocket_connect("/ws/live") as ws:
                ws.receive_json()
                client.post("/api/live/settings", json={"account_id": 10, "build_focus": "weapon"})
                self.assertTrue(ws.receive_json()["delta"]["account_saved"])
                client.post("/api/live/connect", json={"match_id": 1})
                self.assertEqual(ws.receive_json()["connection_status"], "connecting")
                first = ws.receive_json()["delta"]
                self.assertEqual(first["enemy_team"], 1)
                self.assertEqual(first["analysis"]["build_focus"], "weapon")
                self.assertIsNone(first["purchase"]["affordable"])
                delta = ws.receive_json()["delta"]
                self.assertIsNotNone(delta["purchase"]["affordable"])
                self.assertNotIn("analysis", delta)

    def test_item_encoding_and_unknown_ids(self):
        result = inventory(["f940b05500000000", 42, None], {1437614329: {"name": "Melee Lifesteal"}})
        self.assertEqual([item["name"] for item in result], ["Melee Lifesteal", "Unlisted upgrade"])
        self.assertEqual(result[1]["class_name"], "42")

    def test_spectator_and_partial_rows(self):
        self.assertFalse(player_patch({"m_iTeamNum": 1, "m_PlayerDataGlobal__m_nHeroID": 16}, {}, {}))
        self.assertEqual(player_patch({"m_PlayerDataGlobal__m_iPlayerKills": 0}, {}, {}), {"kills": 0})

    def test_roster_delta_timeline_and_stop(self):
        async def broadcast(match_id):
            for i in range(12):
                yield {"m_iszPlayerName": "Sample", "m_unEconAccountID": i + 1, "entity_index": i + 1, "m_iTeamNum": 2 + i % 2,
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
