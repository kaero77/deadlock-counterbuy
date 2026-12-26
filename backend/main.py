"""FastAPI application for Deadlock Counterbuy.

Serves both the verified JSON API (`/api/*`) and the dark esports web dashboard
(`/`) without requiring Node.js or any build step.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import (
    APP_NAME,
    APP_VERSION,
    ASSETS_API_BASE,
    CORE_API_BASE,
    FRONTEND_DIR,
    THREAT_LABELS,
)
from .counter_engine import parse_match_metadata, parse_overwolf_snapshot, recommend_counter_items
from .database import get_db, get_meta, init_db, row_to_hero, row_to_item, utc_now_iso
from .deadlock_client import DeadlockAPIClient, DeadlockAPIError
from .seed_data import DEMO_MATCH_ID
from .sync_service import load_lookup_maps, seed_baseline_data, sync_assets_from_api
from .updater import UpdaterError, apply_update, check_for_updates, get_local_git_info, schedule_process_restart


class DraftAnalyzeRequest(BaseModel):
    enemy_heroes: list[str] = Field(default_factory=list, max_length=6)
    enemy_items: list[str] = Field(default_factory=list, max_length=30)
    build_focus: Literal["balanced", "weapon", "vitality", "spirit"] = "balanced"
    max_cost: int | None = Field(default=None, ge=800, le=12800)
    limit: int = Field(default=8, ge=1, le=20)


class SaveDraftRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    enemy_heroes: list[str] = Field(default_factory=list, max_length=6)
    enemy_items: list[str] = Field(default_factory=list, max_length=30)
    ally_hero: str = Field(default="", max_length=60)
    build_focus: Literal["balanced", "weapon", "vitality", "spirit"] = "balanced"
    notes: str = Field(default="", max_length=500)


def create_app(
    db_path: Path | None = None,
    api_client: DeadlockAPIClient | None = None,
) -> FastAPI:
    client = api_client or DeadlockAPIClient()
    live_clients: set[WebSocket] = set()
    live_current: dict[str, Any] = {
        "connected": False,
        "connection_status": "waiting_for_overwolf",
        "phase": "Waiting for Overwolf",
        "players": [],
        "enemy_players": [],
        "players_count": 0,
        "items_feed_present": False,
        "analysis": {"threats": [], "recommendations": [], "phase_plan": {"early": [], "mid": [], "late": []}},
    }

    async def broadcast_live() -> None:
        stale: list[WebSocket] = []
        for websocket in list(live_clients):
            try:
                await websocket.send_json(live_current)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            live_clients.discard(websocket)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(db_path)
        seed_baseline_data(db_path)
        yield

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="Verified Deadlock match analyzer and counter-buy recommendation companion.",
        lifespan=lifespan,
    )

    # Ensure DB exists even if routes are invoked before lifespan (e.g., certain test setups)
    init_db(db_path)
    seed_baseline_data(db_path)

    # --- Health & Status ---

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        with get_db(db_path) as conn:
            hero_count = conn.execute("SELECT COUNT(*) FROM heroes").fetchone()[0]
            item_count = conn.execute("SELECT COUNT(*) FROM items WHERE item_type = 'upgrade'").fetchone()[0]
            counter_count = conn.execute(
                "SELECT COUNT(*) FROM items WHERE item_type = 'upgrade' AND counter_tags_json != '{}'"
            ).fetchone()[0]
            match_count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
            draft_count = conn.execute("SELECT COUNT(*) FROM saved_drafts").fetchone()[0]
            data_source = get_meta(conn, "data_source", "verified_baseline")
            last_sync_at = get_meta(conn, "last_sync_at")
            seeded_at = get_meta(conn, "seeded_at")

        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "status": "ok",
            "git": get_local_git_info(),
            "data_source": data_source,
            "last_sync_at": last_sync_at,
            "seeded_at": seeded_at,
            "demo_match_id": DEMO_MATCH_ID,
            "counts": {
                "heroes": hero_count,
                "shop_items": item_count,
                "counter_items": counter_count,
                "cached_matches": match_count,
                "saved_drafts": draft_count,
            },
            "endpoints": {
                "assets_api": ASSETS_API_BASE,
                "core_api": CORE_API_BASE,
                "openapi": "https://deadlock-api.com/openapi.json",
            },
            "live_tracking_roadmap": [
                {
                    "phase": "Available Now",
                    "name": "Match ID Analyzer + Manual Live Draft",
                    "status": "ready",
                    "notes": "Uses verified deadlock-api.com match metadata or instant manual hero/item picks.",
                },
                {
                    "phase": "Phase 4A",
                    "name": "Active Match Polling",
                    "status": "planned",
                    "notes": "Uses GET /v1/matches/active when online (limited coverage & polling delay).",
                },
                {
                    "phase": "Phase 4B",
                    "name": "Overwolf Desktop Companion",
                    "status": "in_progress",
                    "notes": "Desktop app shell and live roster bridge are implemented; item-feed availability and in-game runtime still need validation.",
                },
                {
                    "phase": "Phase 4C",
                    "name": "Passive Screen Capture / OCR",
                    "status": "research",
                    "notes": "Second-monitor safe pixel capture; no memory reading, no code injection, no automation.",
                },
            ],
        }

    @app.get("/api/upstream-health")
    async def api_upstream_health() -> dict[str, Any]:
        result = await client.check_health()
        return {
            "reachable": result.reachable,
            "status_code": result.status_code,
            "latency_ms": result.latency_ms,
            "message": result.message,
            "endpoint": result.endpoint,
        }

    @app.post("/api/sync")
    async def api_sync_assets() -> dict[str, Any]:
        try:
            summary = await sync_assets_from_api(client, db_path=db_path)
            return {"ok": True, **summary}
        except DeadlockAPIError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={
                    "error": exc.message,
                    "endpoint": exc.endpoint,
                    "retry_after": exc.retry_after,
                },
            ) from exc

    # --- GitHub Auto-Updater ---

    @app.get("/api/update/status")
    def api_update_local_status() -> dict[str, Any]:
        return get_local_git_info()

    @app.get("/api/update/check")
    def api_update_check() -> dict[str, Any]:
        try:
            return check_for_updates()
        except UpdaterError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"error": exc.message}) from exc

    @app.post("/api/update/apply")
    def api_update_apply() -> dict[str, Any]:
        try:
            return apply_update()
        except UpdaterError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"error": exc.message}) from exc

    @app.post("/api/update/restart")
    def api_update_restart() -> dict[str, Any]:
        schedule_process_restart(delay_seconds=0.7)
        return {"restarting": True, "message": "Restarting Deadlock Counterbuy..."}

    # --- Catalog (Heroes, Items, Threats) ---

    @app.get("/api/threats")
    def api_threats() -> dict[str, Any]:
        return {"threats": THREAT_LABELS}

    @app.get("/api/heroes")
    def api_list_heroes(search: str = Query(default="", max_length=60)) -> dict[str, Any]:
        with get_db(db_path) as conn:
            if search.strip():
                like = f"%{search.strip()}%"
                rows = conn.execute(
                    "SELECT * FROM heroes WHERE name LIKE ? OR role_summary LIKE ? ORDER BY name ASC",
                    (like, like),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM heroes ORDER BY name ASC").fetchall()
        return {"heroes": [row_to_hero(r) for r in rows]}

    @app.get("/api/items")
    def api_list_items(
        slot_type: str = Query(default="", max_length=20),
        counters_only: bool = Query(default=False),
        threats_only: bool = Query(default=False),
        search: str = Query(default="", max_length=60),
    ) -> dict[str, Any]:
        clauses = ["item_type = 'upgrade'"]
        params: list[Any] = []
        if slot_type.strip().lower() in ("weapon", "vitality", "spirit"):
            clauses.append("slot_type = ?")
            params.append(slot_type.strip().lower())
        if counters_only:
            clauses.append("counter_tags_json != '{}'")
        if threats_only:
            clauses.append("threat_tags_json != '{}'")
        if search.strip():
            clauses.append("(name LIKE ? OR description LIKE ?)")
            like = f"%{search.strip()}%"
            params.extend([like, like])

        sql = f"SELECT * FROM items WHERE {' AND '.join(clauses)} ORDER BY COALESCE(tier, 99) ASC, COALESCE(cost, 99999) ASC, name ASC"
        with get_db(db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
        return {"items": [row_to_item(r) for r in rows]}

    # --- Match Analysis ---

    @app.get("/api/matches")
    def api_list_cached_matches() -> dict[str, Any]:
        with get_db(db_path) as conn:
            rows = conn.execute(
                """
                SELECT match_id, fetched_at, source, duration_s, winning_team, start_time
                FROM matches
                ORDER BY fetched_at DESC
                LIMIT 25
                """
            ).fetchall()
        return {
            "matches": [
                {
                    "match_id": r["match_id"],
                    "fetched_at": r["fetched_at"],
                    "source": r["source"],
                    "duration_s": r["duration_s"],
                    "winning_team": r["winning_team"],
                    "start_time": r["start_time"],
                }
                for r in rows
            ]
        }

    @app.get("/api/matches/{match_id}")
    async def api_analyze_match(
        match_id: int,
        enemy_team: int = Query(default=1, ge=0, le=1),
        build_focus: Literal["balanced", "weapon", "vitality", "spirit"] = Query(default="balanced"),
        max_cost: int | None = Query(default=None, ge=800, le=12800),
        refresh: bool = Query(default=False),
    ) -> dict[str, Any]:
        if match_id <= 0:
            raise HTTPException(status_code=400, detail={"error": "Match ID must be a positive integer."})

        source = "deadlock_api_v1"
        fetched_at = utc_now_iso()
        raw_metadata: dict[str, Any] | None = None
        cached = False

        with get_db(db_path) as conn:
            row = conn.execute("SELECT * FROM matches WHERE match_id = ?", (match_id,)).fetchone()
            if row and (not refresh or row["source"] == "demo_sample"):
                raw_metadata = json.loads(row["raw_metadata_json"])
                source = row["source"]
                fetched_at = row["fetched_at"]
                cached = True

        if raw_metadata is None:
            try:
                raw_metadata = await client.fetch_match_metadata(match_id)
            except DeadlockAPIError as exc:
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={
                        "error": exc.message,
                        "endpoint": exc.endpoint,
                        "retry_after": exc.retry_after,
                        "tip": "If this match just ended, wait a minute for community indexing. You can also use Live Draft mode.",
                    },
                ) from exc

            with get_db(db_path) as conn:
                h_ext, h_cls, i_ext, i_cls = load_lookup_maps(conn)
                parsed = parse_match_metadata(raw_metadata, h_ext, h_cls, i_ext, i_cls)
                conn.execute(
                    """
                    INSERT INTO matches (match_id, fetched_at, source, duration_s, winning_team, start_time, raw_metadata_json, parsed_summary_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(match_id) DO UPDATE SET
                        fetched_at = excluded.fetched_at,
                        source = excluded.source,
                        duration_s = excluded.duration_s,
                        winning_team = excluded.winning_team,
                        start_time = excluded.start_time,
                        raw_metadata_json = excluded.raw_metadata_json,
                        parsed_summary_json = excluded.parsed_summary_json
                    """,
                    (
                        match_id,
                        fetched_at,
                        source,
                        parsed.get("duration_s"),
                        parsed.get("winning_team"),
                        parsed.get("start_time"),
                        json.dumps(raw_metadata),
                        json.dumps(parsed),
                    ),
                )

        # Always re-parse against the latest local hero/item catalog so live sync enriches cached matches
        with get_db(db_path) as conn:
            h_ext, h_cls, i_ext, i_cls = load_lookup_maps(conn)
            parsed = parse_match_metadata(raw_metadata, h_ext, h_cls, i_ext, i_cls)
            catalog_items = [row_to_item(r) for r in conn.execute("SELECT * FROM items").fetchall()]

        enemy_players = parsed["teams"][str(enemy_team)]["players"]
        analysis = recommend_counter_items(
            enemy_players=enemy_players,
            catalog_items=catalog_items,
            build_focus=build_focus,
            max_cost=max_cost,
        )

        return {
            "match": parsed,
            "enemy_team": enemy_team,
            "enemy_team_name": parsed["teams"][str(enemy_team)]["name"],
            "source": source,
            "cached": cached,
            "fetched_at": fetched_at,
            "analysis": analysis,
        }

    # --- Active Matches Proxy (transparent live availability) ---

    @app.get("/api/active-matches")
    async def api_active_matches() -> dict[str, Any]:
        try:
            active = await client.fetch_active_matches()
            return {"count": len(active), "matches": active[:20], "source": "deadlock_api_v1"}
        except DeadlockAPIError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"error": exc.message, "endpoint": exc.endpoint},
            ) from exc

    # --- Overwolf desktop companion live session ---

    @app.get("/api/live")
    def api_live_snapshot() -> dict[str, Any]:
        return live_current

    @app.websocket("/ws/live")
    async def websocket_live_dashboard(websocket: WebSocket) -> None:
        await websocket.accept()
        live_clients.add(websocket)
        try:
            await websocket.send_json(live_current)
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            live_clients.discard(websocket)

    @app.websocket("/ws/overwolf")
    async def websocket_overwolf_bridge(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin", "")
        if origin and not origin.startswith("overwolf-extension://"):
            await websocket.close(code=1008, reason="Overwolf app origin required")
            return
        await websocket.accept()
        live_current["connected"] = True
        live_current["connection_status"] = "connected_waiting_for_game"
        await broadcast_live()
        try:
            while True:
                message = await websocket.receive_json()
                if not isinstance(message, dict):
                    continue
                message_type = message.get("type")
                if message_type == "status":
                    live_current["connection_status"] = str(message.get("status") or "connected")
                    live_current["bridge_error"] = message.get("error")
                    await broadcast_live()
                    continue

                raw_snapshot = message.get("snapshot")
                if not isinstance(raw_snapshot, dict):
                    continue
                with get_db(db_path) as conn:
                    h_ext, h_cls, i_ext, i_cls = load_lookup_maps(conn)
                    catalog_items = [row_to_item(row) for row in conn.execute("SELECT * FROM items").fetchall()]
                parsed = parse_overwolf_snapshot(raw_snapshot, h_ext, h_cls, i_ext, i_cls)
                phase_is_live = parsed.get("phase", "").casefold() == "gameinprogress"
                analysis = recommend_counter_items(
                    enemy_players=parsed["enemy_players"],
                    catalog_items=catalog_items,
                    build_focus="balanced",
                    limit=8,
                )
                live_current.clear()
                live_current.update(
                    {
                        **parsed,
                        "connected": True,
                        "connection_status": "in_match" if phase_is_live else "connected_waiting_for_game",
                        "source": "overwolf_gep",
                        "stale": False,
                        "received_at": utc_now_iso(),
                        "analysis": analysis,
                    }
                )
                await broadcast_live()
        except WebSocketDisconnect:
            pass
        finally:
            live_current["connected"] = False
            live_current["connection_status"] = "overwolf_disconnected"
            live_current["stale"] = True
            await broadcast_live()

    # --- Manual Live Draft Analyzer ---

    @app.post("/api/draft/analyze")
    def api_analyze_draft(payload: DraftAnalyzeRequest) -> dict[str, Any]:
        with get_db(db_path) as conn:
            all_heroes = [row_to_hero(r) for r in conn.execute("SELECT * FROM heroes").fetchall()]
            all_items = [row_to_item(r) for r in conn.execute("SELECT * FROM items").fetchall()]

        heroes_by_key = {h["class_name"]: h for h in all_heroes}
        items_by_key = {i["class_name"]: i for i in all_items}

        enemy_players: list[dict[str, Any]] = []
        selected_heroes: list[dict[str, Any]] = []
        for idx, hero_key in enumerate(payload.enemy_heroes):
            hero = heroes_by_key.get(hero_key)
            if not hero:
                raise HTTPException(status_code=400, detail={"error": f"Unknown hero: {hero_key}"})
            selected_heroes.append(hero)
            enemy_players.append(
                {
                    "player_name": f"Enemy {idx + 1}",
                    "hero_class_name": hero["class_name"],
                    "hero_name": hero["name"],
                    "hero_threat_tags": hero["threat_tags"],
                    "active_items": [],
                    "kills": 0,
                    "hero_healing": 0,
                }
            )

        selected_items: list[dict[str, Any]] = []
        for item_key in payload.enemy_items:
            item = items_by_key.get(item_key)
            if not item:
                continue
            selected_items.append(item)

        if selected_items:
            enemy_players.append(
                {
                    "player_name": "Enemy Team Items",
                    "hero_class_name": "team_items",
                    "hero_name": "Enemy Items",
                    "hero_threat_tags": {},
                    "active_items": [
                        {
                            "class_name": it["class_name"],
                            "name": it["name"],
                            "threat_tags": it.get("threat_tags") or {},
                        }
                        for it in selected_items
                    ],
                    "kills": 0,
                    "hero_healing": 0,
                }
            )

        analysis = recommend_counter_items(
            enemy_players=enemy_players,
            catalog_items=all_items,
            build_focus=payload.build_focus,
            max_cost=payload.max_cost,
            limit=payload.limit,
        )

        return {
            "selected_heroes": selected_heroes,
            "selected_items": selected_items,
            "analysis": analysis,
        }

    # --- Saved Drafts ---

    @app.get("/api/drafts")
    def api_list_drafts() -> dict[str, Any]:
        with get_db(db_path) as conn:
            rows = conn.execute("SELECT * FROM saved_drafts ORDER BY updated_at DESC").fetchall()
        return {
            "drafts": [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "enemy_heroes": json.loads(r["enemy_heroes_json"] or "[]"),
                    "enemy_items": json.loads(r["enemy_items_json"] or "[]"),
                    "ally_hero": r["ally_hero"],
                    "build_focus": r["build_focus"],
                    "notes": r["notes"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]
        }

    @app.post("/api/drafts", status_code=201)
    def api_save_draft(payload: SaveDraftRequest) -> dict[str, Any]:
        now = utc_now_iso()
        with get_db(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO saved_drafts (name, enemy_heroes_json, enemy_items_json, ally_hero, build_focus, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.name.strip(),
                    json.dumps(payload.enemy_heroes),
                    json.dumps(payload.enemy_items),
                    payload.ally_hero.strip(),
                    payload.build_focus,
                    payload.notes.strip(),
                    now,
                    now,
                ),
            )
            draft_id = cur.lastrowid
        return {"id": draft_id, "name": payload.name.strip(), "updated_at": now}

    @app.delete("/api/drafts/{draft_id}")
    def api_delete_draft(draft_id: int) -> dict[str, Any]:
        with get_db(db_path) as conn:
            cur = conn.execute("DELETE FROM saved_drafts WHERE id = ?", (draft_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail={"error": "Draft not found."})
        return {"deleted": True, "id": draft_id}

    # --- Static Frontend ---

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return app


app = create_app()
