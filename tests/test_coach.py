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

    def test_sale_needs_three_distinct_corroborated_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(create_app(Path(tmp)/"sales.db", AsyncMock())) as c:
                c.post("/api/live/local").raise_for_status()
                keep = ["upgrade_clip_size", "upgrade_non_player_bonus"]
                full = keep + ["upgrade_metal_skin"]

                def scan(number, items=keep, clear=True, hero=19):
                    card = dict(hero=hero, slot=1, items=items, clear_grid=clear)
                    board = dict(side="right", scans=[card], frame_id=f"{number:032x}")
                    result = c.post("/api/live/scoreboard", json=board)
                    result.raise_for_status()
                    return result.json()["updated"]

                self.assertTrue(scan(0, full))
                for reset in [dict(clear=False), dict(hero=0), dict(items=full)]:
                    for n in (1, 2, 1, 2):
                        self.assertFalse(scan(n))
                    self.assertFalse(scan(3, **reset))
                for n in (4, 5, 6):
                    self.assertFalse(scan(n, keep[:1]))
                for n in (7, 8):
                    self.assertFalse(scan(n))
                self.assertTrue(scan(9))
                state = c.get("/api/live").json()
                self.assertEqual(state["timeline"][0]["event"], "Likely sold Metal Skin")
                self.assertEqual(state["missing"], {})
                self.assertEqual(len(state["players"][0]["active_items"]), 2)
                self.assertTrue(scan(10, full))
                self.assertFalse(scan(11))
                self.assertFalse(scan(12))
                c.post("/api/live/observe", json={"roster":[]}).raise_for_status()
                self.assertTrue(scan(13, full))
                self.assertFalse(scan(14))

    def test_personalized_costs_and_intermediate_upgrades(self):
        from backend.coach import build_preference
        from backend.live_advice import upgrade_prices
        base,mid,top="upgrade_magic_tempo","upgrade_cooldown_reduction","upgrade_transcendent_cooldown"
        def row(key):
            return dict(name=recipes()[key][1],cost=recipes()[key][4],class_name=key)
        self.assertTrue(inventory_events([row(base)],[row(top)])[0].startswith("Upgraded"))
        self.assertFalse(list(upgrade_prices([row(base),row(mid)],{top})))
        self.assertEqual(next(upgrade_prices([row(top)],{base,mid}))["cost"],3200)
        self.assertEqual(next(upgrade_prices([row(top)],{base}))["cost"],6400-row(base)["cost"])
        self.assertEqual(build_preference(7, [], "balanced"),"weapon")
        self.assertEqual(build_preference(7, [base,"upgrade_soaring_spirit"], "balanced"),"spirit")
        self.assertEqual(build_preference(7, [base,"upgrade_soaring_spirit"], "vitality"),"vitality")

    def test_two_sales_require_four_matching_clear_scans(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            keep=["upgrade_clip_size","upgrade_non_player_bonus","upgrade_close_range"]
            def scan(n,items=keep,clear=True):
                card=dict(hero=19,slot=1,clear_grid=clear,items=items)
                return c.post("/api/live/scoreboard",json=dict(side="right",scans=[card],
                              frame_id=f"{n:032x}")).json()["updated"]
            self.assertTrue(scan(0,keep+["upgrade_metal_skin","upgrade_grit"]))
            for n in [1,2,3]:
                self.assertFalse(scan(n))
            self.assertFalse(scan(4,clear=False))
            for n in [5,5,6,7]:
                self.assertFalse(scan(n))
            self.assertTrue(scan(8))
            timeline=c.get("/api/live").json()["timeline"]
            self.assertEqual(len([v for v in timeline if v["event"].startswith("Likely sold")]),2)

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
