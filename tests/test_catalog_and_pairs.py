import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.deadlock_client import CatalogRows
from backend.local_game import combination, item_ids
from backend.main import create_app
from backend.sync_service import _infer_threat_tags_from_properties


class CatalogTests(unittest.TestCase):
    def test_chunk_boundaries_unicode_and_replay(self):
        rows = [{"name": "雪}]," * 50000}, {"id": 4, "nested": [1, {"a": "é"}]}]
        data = CatalogRows(json.dumps(rows, ensure_ascii=False).encode("utf-8-sig"))
        self.assertEqual(list(data), rows)
        self.assertEqual(list(data), rows)
        self.assertEqual(list(CatalogRows(b" [ ] ")), [])

    def test_malformed_arrays(self):
        for payload in (b"", b"{}", b"[1]", b"[{},]", b"[{} {}", b"[{}]x", b"[{"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                list(CatalogRows(payload))

    def test_health_is_not_healing(self):
        for text in ["Bonus Health", "Reduces enemy healing", "Anti-heal"]:
            self.assertNotIn("healing_sustain", _infer_threat_tags_from_properties("upgrade", text, {}))
        self.assertIn("healing_sustain", _infer_threat_tags_from_properties("upgrade", "Lifesteal", {}))


class PairTests(unittest.TestCase):
    def test_excludes_duplicates_uncertain_and_changed_records(self):
        a, b = "upgrade_soaring_spirit", "upgrade_magic_tempo"
        self.assertEqual(combination([a, b])["tag"], "spirit_burst")
        self.assertIsNone(combination([a, a]))
        self.assertIsNone(combination([a, b], [b]))
        self.assertIsNone(combination([a, b], patch={"records": {item_ids()[a]: None}}))
        self.assertEqual(combination(["upgrade_rapid_rounds", "upgrade_titan_round"])["tag"], "bullet_dps")

    def test_confirming_and_losing_evidence_changes_advice(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"test.db", AsyncMock())) as c:
            c.post("/api/live/local").raise_for_status()
            a, b = "upgrade_soaring_spirit", "upgrade_magic_tempo"
            def scan(items, other, review):
                cards = [dict(slot=1, hero=3, items=items, review=review), dict(slot=2, hero=7, items=other)]
                c.post("/api/live/scoreboard", json=dict(side="right", scans=cards)).raise_for_status()
                return c.get("/api/live").json()
            split = scan([a], [b], [])
            self.assertFalse(any(p["combination"] for p in split["players"]))
            first = scan([a,b], [], [b])
            self.assertIsNone(first["players"][0]["combination"])
            edit = dict(session=first["local_context"]["session"], hero=3, item=b, replacement=b)
            c.post("/api/live/correct", json=edit).raise_for_status()
            after = c.get("/api/live").json()
            self.assertTrue(after["players"][0]["combination"])
            def score(result):
                return next(t["score"] for t in result["analysis"]["threats"] if t["key"] == "spirit_burst")
            self.assertAlmostEqual(score(after)-score(first), .5)
            self.assertIsNone(scan([a], [], [])["players"][0]["combination"])
