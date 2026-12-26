import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.deadlock_client import DeadlockAPIClient
from backend.live_advice import upgrade_prices
from backend.main import create_app


class RosterTests(unittest.TestCase):
    def test_offline_catalog_and_persona_cache(self):
        ids = [2048438176, 2048438176, 537527508, 1796564033, 775377419,
               787198704, 787198704, 4104549924, 381961617]
        items = [{"item_id": i} for i in ids] + [{"item_id": 1414025773, "sold_time_s": 80}]
        player = {"account_id": 40, "team": 1, "hero_id": 3, "items": items}
        for status in (200, 503):
            calls = []

            def handler(request):
                if request.url.path.endswith("/players/steam"):
                    calls.append(status)
                    return httpx.Response(status, json=[{"account_id": 40, "personaname": "Sample"}])
                return httpx.Response(200, json={"match_info": {
                    "match_id": 123, "duration_s": 120, "players": [player]}})

            api = DeadlockAPIClient(transport=httpx.MockTransport(handler), max_retries=0)
            with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / "test.db", api)) as c:
                for cached in (False, True):
                    data = c.get("/api/matches/123").json()
                    self.assertEqual(data["cached"], cached)
                    p = data["match"]["teams"]["1"]["players"][0]
                    self.assertEqual(p["hero_name"], "Vindicta")
                    self.assertEqual(p["player_name"], "Sample" if status == 200 else "Name unavailable")
                    self.assertCountEqual(p["abilities"], ["Crow Familiar", "Stake", "Flight", "Assassinate"])
                    self.assertCountEqual([i["name"] for i in p["active_items"]],
                                          ["Rapid Recharge", "Swift Striker", "Active Reload"])
                self.assertEqual(calls, [status])
                self.assertEqual(c.get("/portraits/3.webp").status_code, 200)

    def test_direct_component_price(self):
        item = {"class_name": "upgrade_vex_barrier", "cost": 1600}
        self.assertEqual(list(upgrade_prices([item], {"upgrade_grit"}))[0]["cost"], 800)
        self.assertEqual(item["cost"], 1600)
