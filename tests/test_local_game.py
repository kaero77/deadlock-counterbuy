import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.database import SEASONAL_NAMES, get_db, row_to_item
from backend.local_game import buy_plan_event
from backend.main import create_app
from backend.match_log import LobbyTail


class LocalTests(unittest.TestCase):
    def test_event_items_archived_after_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "db"
            with TestClient(create_app(path, AsyncMock())) as client:
                before = client.get("/api/health").json()["counts"]
                with get_db(path) as conn:
                    conn.executemany(
                        "INSERT INTO items (class_name,name,updated_at,counter_tags_json) VALUES (?,?,?,?)",
                        [(key, key, "today", '{"heal": 1}') for key in SEASONAL_NAMES],
                    )
                    archived = conn.execute("SELECT * FROM items WHERE class_name='upgrade_hand_warmers'").fetchone()
                    self.assertEqual(row_to_item(archived)["name"], "Hand Warmers")
                self.assertEqual(client.get("/api/health").json()["counts"], before)
                rows = client.get("/api/items").json()["items"]
                self.assertTrue(rows)
                self.assertFalse({r["class_name"] for r in rows}.intersection(SEASONAL_NAMES))
                self.assertEqual(client.get("/api/items?search=hand_warmers").json()["items"], [])

    def test_review_is_session_scoped_and_does_not_fake_a_purchase(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            url = "/api/live/correct"
            old, replacement = "upgrade_metal_skin", "upgrade_clip_size"
            card = dict(slot=1, hero=3, items=[old], review=[old])
            c.post("/api/live/scoreboard", json=dict(side="right", scans=[card])).raise_for_status()
            first = c.get("/api/live").json()
            self.assertEqual(first["uncertain"], {"3": [old]})
            edit = dict(session=first["local_context"]["session"], hero=3, item=old, replacement=replacement)
            self.assertEqual(c.post(url, json=dict(edit, session="stale")).status_code, 409)
            self.assertEqual(c.post(url, json=dict(edit, replacement="upgrade_hand_warmers")).status_code, 400)
            c.post(url, json=edit).raise_for_status()
            current = c.get("/api/live").json()
            self.assertEqual(current["uncertain"], {})
            self.assertEqual(current["players"][0]["active_items"][0]["class_name"], replacement)
            self.assertTrue(current["timeline"][0]["event"].startswith("Corrected"))
            self.assertEqual(c.post(url, json=edit).status_code, 409)

    def test_owned_edits_survive_duplicate_and_reject_stale_inventory(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            url = "/api/live/scoreboard"
            code = "upgrade_metal_skin"
            card = dict(slot=1, hero=3, items=[code], review=[code])
            board = dict(side="right", frame_id="a"*32, scans=[card], mine=dict(hero=7, items=[]))
            c.post(url, json=board).raise_for_status()
            first = c.get("/api/live").json()
            session = first["local_context"]["session"]
            correction = dict(session=session, hero=3, item=code, replacement="upgrade_clip_size")
            c.post("/api/live/correct", json=correction).raise_for_status()
            best = c.get("/api/live").json()["prices"][0]["class_name"]
            edit = dict(session=session, hero=7, expected=[], add=best)
            owned = "/api/live/owned"
            self.assertEqual(c.post(owned, json=dict(edit, add="upgrade_hand_warmers")).status_code, 400)
            c.post(owned, json=edit).raise_for_status()
            self.assertEqual(c.post(owned, json=edit).status_code, 409)
            self.assertTrue(c.post(url, json=board).json()["duplicate"])
            result = c.get("/api/live").json()
            self.assertEqual(result["local_context"]["owned"], [best])
            self.assertNotIn(best, [row["class_name"] for row in result["prices"]])
            self.assertEqual(result["uncertain"], {})
            self.assertEqual(result["players"][0]["active_items"][0]["class_name"], "upgrade_clip_size")
            c.post(url, json=dict(board, frame_id="b"*32)).raise_for_status()
            self.assertEqual(c.get("/api/live").json()["local_context"]["owned"], [])
            c.post("/api/live/observe", json={"roster": []}).raise_for_status()
            self.assertEqual(c.post(owned, json=edit).status_code, 409)
            self.assertTrue(c.post(url, json=board).json()["updated"])

    def test_buy_plan_team_only(self):
        text = "[Panorama] [BuyPlan] план: Kelvin vs Vindicta, Infernus | куплено 2 | дальше: Ricochet"
        self.assertEqual(buy_plan_event(text.encode()), (3, 1))
        self.assertIsNone(buy_plan_event(("[Chat] "+text).encode()))
        self.assertIsNone(buy_plan_event(b"[BuyPlan] purchased: Ricochet"))
        self.assertEqual(buy_plan_event("[BuyPlan] новый матч — сброс".encode()), ())
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "console.log"
            tail = LobbyTail(log)
            log.write_text(text+"\n", encoding="utf8")
            events = []
            self.assertIsNone(tail.read(events.append))
            self.assertEqual(events, [(3, 1)])

    def test_my_build_and_match_boundary(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            url = "/api/live/scoreboard"
            board = {"side":"left", "team":0, "scans":[{"hero":3, "slot":1, "items":["upgrade_metal_skin"]}]}
            self.assertTrue(c.post(url,json=board).json()["updated"])
            first = c.get("/api/live").json()
            self.assertEqual(first["enemy_team"], 0)
            best = first["analysis"]["recommendations"][0]["class_name"]
            board["mine"] = {"hero":1, "items":[best]}
            self.assertTrue(c.post(url,json=board).json()["updated"])
            current = c.get("/api/live").json()
            self.assertTrue(current["prices"])
            self.assertNotIn(best, [r["class_name"] for r in current["analysis"]["recommendations"]])
            self.assertFalse(c.post(url,json=board).json()["updated"])
            self.assertEqual(c.post(url,json=dict(board,side="right")).status_code, 409)
            c.post("/api/live/observe",json={"roster":[]})
            self.assertEqual(c.get("/api/live").json()["local_context"], {})

    def test_replace_stale_scoreboard_only_after_full_validation(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            url = "/api/live/scoreboard"
            stale = dict(side="right", scans=[dict(slot=3, hero=3, items=["upgrade_metal_skin"])])
            c.post(url, json=stale).raise_for_status()
            heroes = [86, 77, 35, 16, 79, 17]
            scans = [dict(slot=i, hero=h, items=[]) for i, h in enumerate(heroes, 1)]
            scans[3]["items"] = ["upgrade_lifestrike_gauntlets"]
            board = dict(side="right", scans=scans)
            self.assertEqual(c.post(url, json=board).status_code, 409)
            board["replace_roster"] = True
            self.assertEqual(c.post(url, json=dict(board, scans=scans[:-1])).status_code, 409)
            scans[-1]["items"] = ["invalid"]
            self.assertEqual(c.post(url, json=board).status_code, 400)
            self.assertEqual(c.get("/api/live").json()["players"][0]["hero_id"], 3)
            scans[-1]["items"] = []
            c.post(url, json=board).raise_for_status()
            current = c.get("/api/live").json()
            self.assertEqual([p["hero_id"] for p in current["players"]], heroes)
            self.assertEqual([(p["hero_name"], i["name"]) for p in current["players"]
                              for i in p["active_items"]], [("Calico", "Melee Lifesteal")])
            self.assertFalse(current["missing"])
            self.assertFalse(current["timeline"])
            self.assertTrue(current["analysis"]["recommendations"])

    @patch("backend.main.monotonic", new=lambda: 42.0)
    def test_watched_reset_requires_two_distinct_complete_boards(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            url = "/api/live/scoreboard"
            def scan(heroes, frame, watched=True):
                cards = [dict(slot=i, hero=h, items=["upgrade_metal_skin"] if frame==0 else [])
                         for i,h in enumerate(heroes, 1)]
                return c.post(url,json=dict(scans=cards,watched=watched,side="right",frame_id=f"{frame:032x}"))
            old = [86,77,35,16,79,17]
            new = [88,35,72,19,14,80]
            scan(old,0).raise_for_status()
            first = c.get("/api/live").json()["local_context"]["session"]
            self.assertEqual(scan(new,1,False).status_code,409)
            self.assertEqual(scan(new[:5],2).status_code,409)
            self.assertEqual(scan(old[::-1],3).status_code,409)
            self.assertTrue(scan(new,4).json()["confirm_lineup"])
            self.assertTrue(scan(new,4).json()["confirm_lineup"])
            scan(old,0).raise_for_status()
            self.assertTrue(scan(new,5).json()["confirm_lineup"])
            self.assertEqual(first,c.get("/api/live").json()["local_context"]["session"])
            self.assertTrue(scan(new,6).json()["auto_reset"])
            s=c.get("/api/live").json()
            self.assertNotEqual(first,s["local_context"]["session"])
            self.assertEqual([p["hero_id"] for p in s["players"]],new)
            self.assertFalse(s["timeline"] or s["missing"] or any(p["active_items"] for p in s["players"]))

    def test_owned_items_survive_unclear_scans_and_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db", AsyncMock())) as c:
            c.post("/api/live/local")
            def scan(items,clear):
                board=dict(side="right",scans=[dict(hero=19,slot=1)],
                           mine=dict(hero=7,items=items,clear_grid=clear))
                c.post("/api/live/scoreboard",json=board).raise_for_status()
                return c.get("/api/live").json()["local_context"]["owned"]
            part,final="upgrade_magic_tempo","upgrade_transcendent_cooldown"
            self.assertEqual(scan([part],True),[part])
            self.assertEqual(scan([],False),[part])
            self.assertEqual(scan([final],False),[final])
            self.assertEqual(scan([],True),[])

    def test_full_scoreboard_and_replacement(self):
        import json
        templates = json.loads((Path(__file__).parents[1] / "frontend/item-templates.json").read_text("utf8"))
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"db",AsyncMock())) as c:
            c.post("/api/live/local")
            scans = [{"hero":0,"slot":i+1,"items":[item[0] for item in templates[i*12:i*12+12]]}
                     for i in range(6)]
            self.assertTrue(c.post("/api/live/scoreboard",json={"scans":scans}).json()["updated"])
            snapshot = c.get("/api/live").json()
            self.assertEqual([len(p["active_items"]) for p in snapshot["players"]], [12]*6)
            self.assertTrue(snapshot["analysis"]["recommendations"])
            replacement = templates[80][0]
            self.assertTrue(c.post("/api/live/scoreboard",json={"scans":[{"hero":0,"slot":6,"items":[replacement]}]}).json()["updated"])
            last = next(p for p in c.get("/api/live").json()["players"] if p["hero_id"] == -6)
            self.assertIn(replacement,[i["class_name"] for i in last["active_items"]])

    def test_local_items_no_network_and_persistence(self):
        api = AsyncMock()

        @contextmanager
        def watch(on_match, on_lineup):
            on_lineup((1, 3))
            yield True

        with tempfile.TemporaryDirectory() as tmp, patch("backend.main.watch_log", watch):
            db = Path(tmp) / "test.db"
            with TestClient(create_app(db,api)) as c:
                self.assertEqual(c.post("/api/live/observe", json={"hero": 3}).status_code, 409)
                self.assertTrue(c.post("/api/live/local").json()["local_only"])
                for _ in range(10):
                    state = c.get("/api/live").json()
                    if state.get("players_count") == 2:
                        break
                self.assertEqual(state["players_count"], 2)
                self.assertEqual(state["connection_status"], "local_game")
                self.assertFalse(state["connected"])
                self.assertFalse(state["auto_detect"])
                self.assertIn("Stake",state["players"][1]["abilities"])
                for key in ["upgrade_blitz_bullets","upgrade_health_stealing_magic"]:
                    data = {"hero": 3, "items": [key,key]}
                    self.assertTrue(c.post("/api/live/observe",json=data).json()["updated"])
                    state = c.get("/api/live").json()
                    self.assertEqual(state["players"][0]["active_items"], [])
                    self.assertEqual([i["class_name"] for i in state["players"][1]["active_items"]], [key])
                    self.assertTrue(state["analysis"]["recommendations"])
                self.assertEqual(c.post("/api/live/observe",json={"items":["invalid"]}).status_code,400)
                url = "/api/live/scoreboard"
                batch = {"scans": [{"hero": 1, "slot":1, "items": ["upgrade_blitz_bullets"]}, {"hero": 3, "slot":2}]}
                self.assertTrue(c.post(url, json=batch).json()["updated"])
                with patch("backend.main.analyze_local") as engine:
                    self.assertFalse(c.post(url, json=batch).json()["updated"])
                    engine.assert_not_called()
                self.assertEqual(c.post(url, json={"scans":[{"hero":6,"slot":3},{"hero":3,"slot":2,"items":["bad"]}]}).status_code,400)
                players = c.get("/api/live").json()["players"]
                self.assertEqual(len(players), 2)
                self.assertEqual(players[1]["active_items"][0]["class_name"], key)
                c.post("/api/live/observe",json={"roster":[]})
                unknown = {"slot":1, "hero":0, "items":[key]}
                self.assertTrue(c.post(url,json={"scans":[unknown]}).json()["updated"])
                self.assertEqual(c.get("/api/live").json()["players"][0]["hero_name"], "Enemy slot 1")
                self.assertTrue(c.post(url,json={"scans":[{"hero":6,"slot":1}]}).json()["updated"])
                resolved = c.get("/api/live").json()["players"]
                self.assertEqual([(p["hero_id"],len(p["active_items"])) for p in resolved], [(6,1)])
                c.post("/api/live/observe",json={"roster":[]})
                self.assertFalse(c.get("/api/live").json()["players"])
            with TestClient(create_app(db,api)) as c:
                self.assertTrue(c.get("/api/live/settings").json()["local_only"])
                c.delete("/api/live")
                self.assertEqual(c.post(url, json={"scans":[{"hero":1,"slot":1}]}).status_code,409)
                self.assertFalse(c.get("/api/live/settings").json()["local_only"])
            self.assertFalse(api.method_calls)
