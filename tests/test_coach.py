import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.coach import phase_advice, phase_hint, inventory_events, recipes, plans, SKILLS
from backend.main import create_app
from backend.performance import snapshot


class CoachTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows process counters")
    def test_resource_counters(self):
        self.assertGreater(snapshot()["process"]["working_set_mb"], 0)
        time.sleep(.02)
        self.assertIsNotNone(snapshot()["process"]["cpu_percent_sample"])

    def test_phase_sources_and_minimum(self):
        self.assertIsNone(phase_hint([{"souls": 30000}] * 2)[0])
        for worth, stage in [(8000, "early"), (10000, "mid"), (25000, "late")]:
            self.assertEqual(phase_hint([{"souls": worth}] * 3)[0], stage)
        self.assertEqual(phase_hint([{"active_items":[{"cost": 3200}]*4}]*3)[0], "mid")

    def test_all_kits_and_ownership(self):
        self.assertEqual(set(map(str, SKILLS)), set(plans()))
        for hero in SKILLS:
            enemy = [{"hero_id": hero}]
            picks = phase_advice({}, enemy, 7, [], "balanced", {})["options"]
            self.assertTrue(all(v[0]["reasons"][0]["ability"] for v in picks.values()))
            owned = [picks["mid"][0]["class_name"]]
            self.assertFalse(phase_advice({}, enemy, 7, owned, "balanced", {})["options"]["mid"])
            self.assertFalse(phase_advice({}, enemy, 7, [], "balanced",
                                         {"affected":[str(hero)]})["options"]["early"])

    def test_upgrade(self):
        code, recipe = next((k,r) for k,r in recipes().items() if r[5])
        changes = inventory_events([{"name":"Part", "class_name":recipe[5][0]}],
                                   [{"name":"Final","class_name":code}])
        self.assertEqual(changes, ["Upgraded Part → Final"])

    def test_snapshot_and_uncertain_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"reviews.db"
            with TestClient(create_app(path, AsyncMock())) as c:
                self.assertEqual(c.post("/api/reviews",json={}).status_code,409)
                c.post("/api/live/local")
                board = {"side":"right","scans":[{"hero":19,"slot":1,"items":["upgrade_metal_skin"]}]}
                c.post("/api/live/scoreboard",json=board).raise_for_status()
                board["scans"][0]["items"]=[]
                self.assertFalse(c.post("/api/live/scoreboard",json=board).json()["updated"])
                state = c.get("/api/live").json()
                self.assertEqual(state["missing"]["19"],["upgrade_metal_skin"])
                self.assertEqual(len(state["players"][0]["active_items"]),1)
                c.post("/api/live/observe",json={"hero":19,"items":[]}).raise_for_status()
                self.assertEqual(c.get("/api/live").json()["timeline"][0]["event"],"Removed Metal Skin")
                ident=c.post("/api/reviews",json={"stage":"late"}).json()["id"]
                c.post("/api/live/observe",json={"roster":[]})
                self.assertFalse(c.get("/api/live").json()["timeline"])
            with TestClient(create_app(path,AsyncMock())) as c:
                review=c.get("/api/reviews").json()["reviews"][0]
                self.assertNotIn("account_id",str(review))
                self.assertEqual(review["options"][0]["reasons"][0]["ability"],"Killing Blow")
                c.delete(f"/api/reviews/{ident}").raise_for_status()
                self.assertFalse(c.get("/api/reviews").json()["reviews"])
