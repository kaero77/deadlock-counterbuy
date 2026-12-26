"""Automated tests for Deadlock Counterbuy (stdlib unittest + FastAPI TestClient)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.counter_engine import extract_active_player_items, parse_match_metadata, recommend_counter_items
from backend.database import get_db, init_db, row_to_hero, row_to_item
from backend.deadlock_client import DeadlockAPIClient, DeadlockAPIError
from backend.main import create_app
from backend.seed_data import DEMO_MATCH_ID
from backend.sync_service import load_lookup_maps, seed_baseline_data, sync_assets_from_api
from backend.updater import UpdaterError, apply_update, check_for_updates, get_local_git_info


class CounterbuyEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        seed_baseline_data(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _load_catalog(self):
        with get_db(self.db_path) as conn:
            heroes = {r["class_name"]: row_to_hero(r) for r in conn.execute("SELECT * FROM heroes").fetchall()}
            items = [row_to_item(r) for r in conn.execute("SELECT * FROM items").fetchall()]
        return heroes, items

    def test_seed_is_idempotent(self) -> None:
        second = seed_baseline_data(self.db_path)
        self.assertEqual(second["heroes_added"], 0)
        self.assertEqual(second["items_added"], 0)

    def test_extract_active_player_items_filters_sold(self) -> None:
        raw = [
            {"upgrade_id": 101, "sold_time_s": 0},
            {"upgrade_id": 102, "sold_time_s": 612},
            {"upgrade_id": 103},
        ]
        active, sold = extract_active_player_items(raw)
        self.assertEqual([x["upgrade_id"] for x in active], [101, 103])
        self.assertEqual([x["upgrade_id"] for x in sold], [102])

    def test_anti_heal_recommended_vs_heavy_sustain_comp(self) -> None:
        heroes, items = self._load_catalog()
        enemies = [
            {"hero_name": "Abrams", "hero_threat_tags": heroes["hero_atlas"]["threat_tags"], "active_items": [{"name": "Leech", "threat_tags": {"healing_sustain": 2.6}}]},
            {"hero_name": "Lady Geist", "hero_threat_tags": heroes["hero_ghost"]["threat_tags"], "active_items": []},
            {"hero_name": "Infernus", "hero_threat_tags": heroes["hero_inferno"]["threat_tags"], "active_items": []},
        ]
        res = recommend_counter_items(enemies, items, build_focus="balanced", limit=5)
        top_names = [r["name"] for r in res["recommendations"]]
        self.assertTrue(
            any(name in top_names for name in ("Decay", "Toxic Bullets", "Healbane")),
            f"Expected anti-heal in top recommendations, got {top_names}",
        )
        self.assertEqual(res["threats"][0]["key"], "healing_sustain")

    def test_knockdown_prioritized_vs_airborne_and_channels(self) -> None:
        heroes, items = self._load_catalog()
        enemies = [
            {"hero_name": "Vindicta", "hero_threat_tags": heroes["hero_hornet"]["threat_tags"], "active_items": []},
            {"hero_name": "Grey Talon", "hero_threat_tags": heroes["hero_orion"]["threat_tags"], "active_items": []},
            {"hero_name": "Dynamo", "hero_threat_tags": heroes["hero_dynamo"]["threat_tags"], "active_items": []},
        ]
        res = recommend_counter_items(enemies, items, build_focus="spirit", limit=5)
        self.assertEqual(res["recommendations"][0]["name"], "Knockdown")
        self.assertIn("Vindicta", res["recommendations"][0]["explanation"]["who_it_counters"])

    def test_budget_filter_excludes_expensive_items(self) -> None:
        heroes, items = self._load_catalog()
        enemies = [
            {"hero_name": "Haze", "hero_threat_tags": heroes["hero_haze"]["threat_tags"], "active_items": []},
            {"hero_name": "Seven", "hero_threat_tags": heroes["hero_gigawatt"]["threat_tags"], "active_items": []},
        ]
        res = recommend_counter_items(enemies, items, max_cost=1600, limit=10)
        self.assertTrue(res["recommendations"])
        for rec in res["recommendations"]:
            self.assertLessEqual(rec["cost"], 1600)


class DeadlockClientAndSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "sync.db"
        init_db(self.db_path)
        seed_baseline_data(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_sync_preserves_verified_counter_tags_and_adds_live_ids(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/heroes"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": 13,
                            "class_name": "hero_haze",
                            "name": "Haze",
                            "images": {"icon_hero_card_webp": "https://assets.deadlock-api.com/images/haze.webp"},
                        }
                    ],
                )
            if request.url.path.endswith("/items"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": 1254091416,
                            "class_name": "upgrade_target_stun",
                            "name": "Knockdown",
                            "type": "upgrade",
                            "item_slot_type": "spirit",
                            "item_tier": "3",
                            "cost": 3200,
                            "activation": "press",
                            "shopable": True,
                            "description": {"desc": "Drops an anvil <svg width=\"16\"><path d=\"M0 0\"/></svg> that stuns targets and grounds flyers."},
                            "shop_image_webp": "https://assets-bucket.deadlock-api.com/knockdown.webp",
                        },
                        {
                            "id": 9001,
                            "class_name": "ability_haze_smoke",
                            "name": "Smoke Bomb",
                            "type": "ability",
                            "heroes": [13],
                            "description": {"desc": "Fade from sight."},
                        },
                    ],
                )
            return httpx.Response(404)

        client = DeadlockAPIClient(transport=httpx.MockTransport(handler))
        summary = asyncio.run(sync_assets_from_api(client, db_path=self.db_path))
        self.assertEqual(summary["heroes_synced"], 1)
        self.assertEqual(summary["items_synced"], 2)

        with get_db(self.db_path) as conn:
            kd = row_to_item(conn.execute("SELECT * FROM items WHERE class_name = 'upgrade_target_stun'").fetchone())
            haze = row_to_hero(conn.execute("SELECT * FROM heroes WHERE class_name = 'hero_haze'").fetchone())

        self.assertEqual(kd["external_id"], 1254091416)
        self.assertEqual(kd["source"], "deadlock_api_v1")
        self.assertTrue(kd["is_active"])
        self.assertNotIn("<svg", kd["description"])
        self.assertIn("airborne", kd["counter_tags"])
        self.assertEqual(haze["external_id"], 13)
        self.assertEqual(len(haze["abilities"]), 1)

    def test_client_handles_503_retry_after(self) -> None:
        calls = {"n": 0}

        def handler(_request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(503, headers={"Retry-After": "0"})
            return httpx.Response(200, json={"match_info": {"match_id": 42, "players": []}})

        client = DeadlockAPIClient(transport=httpx.MockTransport(handler), max_retries=1)
        data = asyncio.run(client.fetch_match_metadata(42))
        self.assertEqual(data["match_info"]["match_id"], 42)
        self.assertEqual(calls["n"], 2)

    def test_client_raises_404_error(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        client = DeadlockAPIClient(transport=httpx.MockTransport(handler), max_retries=0)
        with self.assertRaises(DeadlockAPIError) as ctx:
            asyncio.run(client.fetch_match_metadata(123456))
        self.assertEqual(ctx.exception.status_code, 404)


class FastAPIRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "api.db"

        def mock_handler(request: httpx.Request) -> httpx.Response:
            if "/matches/777777/metadata" in request.url.path:
                return httpx.Response(
                    200,
                    json={
                        "match_info": {
                            "match_id": 777777,
                            "duration_s": 1500,
                            "winning_team": 0,
                            "players": [
                                {
                                    "account_id": 1,
                                    "team": 1,
                                    "hero_class_name": "hero_haze",
                                    "kills": 10,
                                    "deaths": 2,
                                    "assists": 4,
                                    "net_worth": 30000,
                                    "items": [
                                        {"class_name": "upgrade_bullet_lifesteal", "sold_time_s": 500},
                                        {"class_name": "upgrade_ricochet", "sold_time_s": 0},
                                    ],
                                }
                            ],
                        }
                    },
                )
            return httpx.Response(503, headers={"Retry-After": "5"})

        mock_client = DeadlockAPIClient(transport=httpx.MockTransport(mock_handler), max_retries=0)
        self.app = create_app(db_path=self.db_path, api_client=mock_client)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_frontend_and_health(self) -> None:
        index = self.client.get("/")
        self.assertEqual(index.status_code, 200)
        self.assertIn("DEADLOCK", index.text)

        css = self.client.get("/static/styles.css")
        self.assertEqual(css.status_code, 200)

        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["status"], "ok")
        self.assertGreaterEqual(body["counts"]["heroes"], 20)
        self.assertGreaterEqual(body["counts"]["counter_items"], 14)

    def test_demo_match_analysis(self) -> None:
        resp = self.client.get(f"/api/matches/{DEMO_MATCH_ID}?enemy_team=1")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["source"], "demo_sample")
        self.assertGreater(len(data["analysis"]["recommendations"]), 0)
        # Ensure Haze's sold item was excluded
        haze = next(p for p in data["match"]["teams"]["1"]["players"] if p["hero_class_name"] == "hero_haze")
        self.assertEqual(haze["sold_items_count"], 1)

    def test_live_match_fetch_and_cache(self) -> None:
        first = self.client.get("/api/matches/777777?enemy_team=1")
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.json()["cached"])

        second = self.client.get("/api/matches/777777?enemy_team=1")
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["cached"])

    def test_invalid_and_unavailable_match_errors(self) -> None:
        bad = self.client.get("/api/matches/0")
        self.assertEqual(bad.status_code, 400)

        busy = self.client.get("/api/matches/888888")
        self.assertEqual(busy.status_code, 503)

    def test_draft_analyze_and_crud(self) -> None:
        analyze = self.client.post(
            "/api/draft/analyze",
            json={
                "enemy_heroes": ["hero_haze", "hero_atlas", "hero_hornet"],
                "enemy_items": ["upgrade_leech"],
                "build_focus": "vitality",
            },
        )
        self.assertEqual(analyze.status_code, 200)
        self.assertTrue(analyze.json()["analysis"]["recommendations"])

        created = self.client.post(
            "/api/drafts",
            json={
                "name": "Ranked Test Comp",
                "enemy_heroes": ["hero_haze", "hero_atlas"],
                "enemy_items": ["upgrade_leech"],
                "build_focus": "balanced",
                "notes": "Watch out for Haze ult",
            },
        )
        self.assertEqual(created.status_code, 201)
        draft_id = created.json()["id"]

        listed = self.client.get("/api/drafts")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["drafts"]), 1)

        deleted = self.client.delete(f"/api/drafts/{draft_id}")
        self.assertEqual(deleted.status_code, 200)

        missing = self.client.delete(f"/api/drafts/{draft_id}")
        self.assertEqual(missing.status_code, 404)


class UpdaterTests(unittest.TestCase):
    def _git(self, args: list[str], cwd: Path) -> None:
        res = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, msg=f"git {' '.join(args)} failed: {res.stderr}")

    def _make_repo_pair(self, root: Path) -> tuple[Path, Path, Path]:
        bare = root / "remote.git"
        author = root / "author"
        client_repo = root / "client"
        bare.mkdir()
        self._git(["init", "--bare", "-b", "main"], bare)
        self._git(["clone", str(bare), str(author)], root)
        self._git(["config", "user.name", "Test"], author)
        self._git(["config", "user.email", "test@example.com"], author)
        (author / "app.txt").write_text("v1\n", encoding="utf-8")
        self._git(["add", "app.txt"], author)
        self._git(["commit", "-m", "initial commit"], author)
        self._git(["push", "-u", "origin", "main"], author)

        self._git(["clone", str(bare), str(client_repo)], root)
        self._git(["config", "user.name", "Client"], client_repo)
        self._git(["config", "user.email", "client@example.com"], client_repo)
        return bare, author, client_repo

    def test_check_and_apply_fast_forward_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, author, client_repo = self._make_repo_pair(root)

            # Initially up to date
            status_before = check_for_updates(client_repo)
            self.assertFalse(status_before["update_available"])
            self.assertEqual(status_before["behind_count"], 0)

            # Push a new commit to the bare remote
            (author / "app.txt").write_text("v2\n", encoding="utf-8")
            self._git(["add", "app.txt"], author)
            self._git(["commit", "-m", "feat: upgrade to v2"], author)
            self._git(["push", "origin", "main"], author)

            status_new = check_for_updates(client_repo)
            self.assertTrue(status_new["update_available"])
            self.assertTrue(status_new["can_apply"])
            self.assertEqual(status_new["behind_count"], 1)
            self.assertEqual(status_new["incoming_commits"][0]["message"], "feat: upgrade to v2")

            applied = apply_update(client_repo, install_requirements=False)
            self.assertTrue(applied["updated"])
            self.assertIn("app.txt", applied["changed_files"])
            self.assertEqual((client_repo / "app.txt").read_text(encoding="utf-8"), "v2\n")

    def test_refuses_update_when_working_tree_is_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, author, client_repo = self._make_repo_pair(root)

            (author / "app.txt").write_text("v2\n", encoding="utf-8")
            self._git(["add", "app.txt"], author)
            self._git(["commit", "-m", "remote change"], author)
            self._git(["push", "origin", "main"], author)

            # Dirty tracked file on client side
            (client_repo / "app.txt").write_text("local edit\n", encoding="utf-8")
            info = get_local_git_info(client_repo)
            self.assertTrue(info["dirty"])

            with self.assertRaises(UpdaterError) as ctx:
                apply_update(client_repo, install_requirements=False)
            self.assertEqual(ctx.exception.status_code, 409)
            self.assertEqual((client_repo / "app.txt").read_text(encoding="utf-8"), "local edit\n")


if __name__ == "__main__":
    unittest.main()
