import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.database import get_db, get_meta, set_meta
from backend.main import create_app
from backend.recovery import KEY

URL = "/api/live/recovery"
BOARD = "/api/live/scoreboard"
ITEM = "upgrade_metal_skin"
CLIP = "upgrade_clip_size"


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.board = dict(side="left", team=0, frame_id="a"*32,
                          mine=dict(hero=7, items=[CLIP]),
                          scans=[dict(slot=1, hero=3, items=[ITEM, CLIP])])
        with self.start() as c:
            c.post("/api/live/local").raise_for_status()
            c.post(BOARD, json=self.board).raise_for_status()
            self.board.update(frame_id="b"*32, scans=[dict(slot=1, hero=3, items=[ITEM], review=[ITEM])])
            c.post(BOARD, json=self.board).raise_for_status()
            self.before = self.live(c)

    def start(self):
        return TestClient(create_app(self.path, AsyncMock()))

    def live(self, c):
        return c.get("/api/live").json()

    def test_resume_requires_confirmation_and_fresh_session(self):
        with self.start() as c:
            state = self.live(c)
            self.assertEqual(state["players"], [])
            self.assertEqual(state["recovery"]["items"], 2)
            request = dict(action="resume", token=state["recovery"]["token"])
            self.assertEqual(c.post(URL, json=dict(request, token="old")).status_code, 409)
            c.post(URL, json=request).raise_for_status()
            now = self.live(c)
            self.assertNotEqual(now["local_context"]["session"], self.before["local_context"]["session"])
            self.assertTrue(now["local_context"]["restored"])
            for key in ["hero", "owned", "side", "team"]:
                self.assertEqual(now["local_context"][key], self.before["local_context"][key])
            for key in ["timeline", "missing", "uncertain", "analysis"]:
                self.assertEqual(now[key], self.before[key])
            self.assertEqual(c.post(URL, json=request).status_code, 409)
            self.assertTrue(c.post(BOARD, json=self.board).json()["duplicate"])
            c.post(BOARD, json=dict(self.board, frame_id="c"*32)).raise_for_status()
            self.assertNotIn("restored", self.live(c)["local_context"])

    def test_new_scan_wins(self):
        with self.start() as c:
            token = self.live(c)["recovery"]["token"]
            c.post(BOARD, json=dict(side="right", scans=[dict(slot=1, hero=7)])).raise_for_status()
            self.assertEqual(c.post(URL, json=dict(action="resume", token=token)).status_code, 409)
            self.assertEqual([p["hero_id"] for p in self.live(c)["players"]], [7])
            c.post("/api/live/observe", json={"roster": []}).raise_for_status()
        with self.start() as c:
            self.assertIsNone(self.live(c)["recovery"])

    def test_discard(self):
        with self.start() as c:
            token = self.live(c)["recovery"]["token"]
            c.post(URL, json=dict(action="discard", token=token)).raise_for_status()
        with self.start() as c:
            self.assertIsNone(self.live(c)["recovery"])

    def test_corrupt_expired_and_unknown(self):
        with get_db(self.path) as conn:
            raw = get_meta(conn, KEY)
        self.assertNotIn("account_id", raw)
        self.assertNotIn("analysis", raw)
        for value in ["{", json.dumps(dict(json.loads(raw), at=1)), raw.replace(ITEM, "unknown")]:
            with get_db(self.path) as conn:
                set_meta(conn, KEY, value)
            with self.start() as c:
                self.assertIsNone(self.live(c)["recovery"])

    def test_duplicate_writes_and_failed_checkpoint(self):
        with self.start() as c:
            token = self.live(c)["recovery"]["token"]
            with patch("backend.recovery.set_meta", side_effect=sqlite3.OperationalError()) as write:
                c.post(URL, json=dict(action="resume", token=token)).raise_for_status()
                c.post(BOARD, json=self.board).raise_for_status()
                write.assert_not_called()
                c.post("/api/live/observe", json=dict(hero=3, items=[CLIP])).raise_for_status()
                write.assert_called_once()
            self.assertTrue(self.live(c)["recovery_warning"])
            self.assertEqual(self.live(c)["players"][0]["active_items"][0]["class_name"], CLIP)
            c.post("/api/live/observe", json={"roster": []}).raise_for_status()
            self.assertIsNone(self.live(c)["recovery_warning"])

    def test_expiry_after_launch(self):
        with self.start() as c:
            token = self.live(c)["recovery"]["token"]
            with patch("backend.recovery.time.time", return_value=10**10):
                self.assertEqual(c.post(URL, json=dict(action="resume", token=token)).status_code, 409)
            self.assertIsNone(self.live(c)["recovery"])
