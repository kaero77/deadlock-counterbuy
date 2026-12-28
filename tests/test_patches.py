import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.config import APP_VERSION
from backend.main import create_app
from backend.patches import due, installed_build, validate
from backend.database import get_db, get_meta, init_db
from backend.sync_service import seed_baseline_data, store_assets


class PatchTests(unittest.TestCase):
    def test_only_installed_build_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.acf"
            self.assertIsNone(installed_build(path))
            path.write_text('"TargetBuildID" "442"\n"buildid" "441"')
            self.assertEqual(installed_build(path), "441")
            path.write_text('"TargetBuildID" "442"')
            self.assertIsNone(installed_build(path))

    def test_build_change_daily_refresh_and_backoff(self):
        data = dict(synced_build="44", success=50, version=APP_VERSION)
        self.assertFalse(due(None, data, 100))
        self.assertFalse(due("44", data, 100))
        self.assertTrue(due("44", data, 86500))
        self.assertTrue(due("45", data, 100))
        data.update(failed=True, attempt=100, attempt_build="45", backoff=3600)
        self.assertFalse(due("45", data, 2000))
        self.assertTrue(due("45", data, 3700))
        self.assertTrue(due("46", data, 200))

    def test_incomplete_response_keeps_database(self):
        api = AsyncMock()
        api.fetch_heroes.return_value = []
        api.fetch_items.return_value = []
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp)/"test.db", api)) as c:
            before = c.get("/api/items").json()
            self.assertEqual(c.post("/api/sync").status_code, 503)
            self.assertEqual(c.get("/api/items").json(), before)
            self.assertTrue(c.get("/api/live").json()["patch_status"]["failed"])
            self.assertEqual(c.get("/api/guide-patch").json(), {})

    def test_seasonal_entries_do_not_mask_missing_standard_items(self):
        heroes = [dict(id=i, name=str(i), class_name=f"h{i}", player_selectable=True,
                       items={f"signature{j}": f"a{j}" for j in range(1, 5)}) for i in range(42)]
        items = [dict(id=i, name=str(i), class_name=f"a{i}", type="ability") for i in range(620)]
        items += [dict(id=620+i, name=str(i), class_name=f"i{i}", type="upgrade", shopable=True,
                       cost=800) for i in range(160)]
        validate(heroes, items)
        items[-1]["class_name"] = "upgrade_hand_warmers"
        with self.assertRaisesRegex(ValueError, "Incomplete asset catalog"):
            validate(heroes, items)

    def test_duplicate_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate([dict(id=1, class_name="a", name="one"), dict(id=1, class_name="b", name="two")], [])

    def test_failed_write_rolls_back_catalog_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"db"
            init_db(db)
            seed_baseline_data(db)
            with get_db(db) as conn:
                before = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            with patch("backend.sync_service.set_meta", side_effect=RuntimeError("failed")):
                with self.assertRaises(RuntimeError):
                    store_assets([], [], db, {}, {})
            with get_db(db) as conn:
                self.assertEqual(before, conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])
                self.assertIsNone(get_meta(conn, "patch_catalog"))
