"""FastAPI application for Deadlock Counterbuy.

Serves both the verified JSON API (`/api/*`) and the dark esports web dashboard
(`/`) without requiring Node.js or any build step.
"""

from __future__ import annotations

import sys
from .game_presence import watch_deadlock, BUILD_CHANGED
from .local_game import analyze_local, combination
from .match_log import watch_log
import json
from time import monotonic, time
from uuid import uuid4
from . import patches, coach
import asyncio
from time import perf_counter
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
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
from .counter_engine import parse_match_metadata, recommend_counter_items
from .recovery import Decision, Recovery
from .database import SEASONAL_NAMES, SHOP_WHERE, get_db, get_meta, init_db, row_to_hero, row_to_item, set_meta, utc_now_iso
from .deadlock_client import DeadlockAPIClient, DeadlockAPIError
from .live_advice import purchase_options, score_live
from .live_tracking import LiveRateLimit, LiveTrackingError, RelayUnavailable, asset_index, fill_live_ids, player_patch, stream_live_table
from .performance import measure, record_duration, record_websocket_send, snapshot as performance_snapshot
from .seed_data import DEMO_MATCH_ID
from .sync_service import load_lookup_maps, seed_baseline_data, store_assets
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


class Observation(BaseModel):
    hero: int = Field(default=0, ge=-6)
    items: list[str] = Field(default_factory=list, max_length=16)
    roster: list[int] | None = Field(default=None, max_length=6)


class OwnedEdit(BaseModel):
    session: str
    hero: int
    expected: list[str] = Field(max_length=12)
    remove: str | None = None
    add: str | None = None


class ItemCorrection(BaseModel):
    session: str
    hero: int
    item: str
    replacement: str


class ScannedCard(BaseModel):
    review: list[str] = Field(default_factory=list, max_length=12)
    clear_grid: bool = False
    hero: int = Field(ge=0)
    slot: int = Field(ge=1, le=6)
    items: list[str] = Field(default_factory=list, max_length=12)


class ReviewRequest(BaseModel):
    stage: Literal["early", "mid", "late"] | None = None
    wallet: int | None = Field(default=None, ge=0, le=1000000)


class MyBuild(BaseModel):
    clear_grid: bool = True
    hero: int = Field(gt=0)
    items: list[str] = Field(default_factory=list, max_length=12)


class Scoreboard(BaseModel):
    watched: bool = False
    replace_roster: bool = False
    frame_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    team: Literal[0, 1] | None = None
    side: Literal["left", "right"] | None = None
    mine: MyBuild | None = None
    scans: list[ScannedCard] = Field(min_length=1, max_length=6)


class LiveConnectRequest(BaseModel):
    auto_detect: bool | None = None
    match_id: int = Field(..., gt=0)
    account_id: int | None = Field(default=None, ge=1, le=4_294_967_295)
    enemy_team: Literal[0, 1] | None = None


class LiveSettingsRequest(BaseModel):
    build_focus: Literal["balanced", "weapon", "vitality", "spirit"] = "balanced"
    auto_detect: bool = False
    account_id: int | None = Field(default=None, ge=1, le=4_294_967_295)
    performance_mode: Literal["performance", "balanced", "detailed"] = "balanced"


def create_app(
    db_path: Path | None = None,
    api_client: DeadlockAPIClient | None = None,
) -> FastAPI:
    client = api_client or DeadlockAPIClient()
    # Injected test and offline clients can still provide a regular list.
    fetch_catalog = client.fetch_catalog_items if api_client is None else client.fetch_items
    personas = {}

    async def resolve_names(players):
        ids = {p["account_id"] for p in players if isinstance(p.get("account_id"), int)
               and p["account_id"] > 0 and not p.get("player_name")}
        missing = [i for i in ids if personas.get(i, (0, ""))[0] < monotonic()]
        if missing:
            try:
                names = await asyncio.wait_for(client.fetch_personas(missing), timeout=5)
            except asyncio.TimeoutError:
                names = {}
            for i in missing:
                personas[i] = (monotonic() + (3600 if i in names else 60), names.get(i, ""))
            while len(personas) > 512:
                personas.pop(next(iter(personas)))
        for p in players:
            if not p.get("player_name"):
                p["player_name"] = personas.get(p.get("account_id"), (0, ""))[1] or "Name unavailable"

    live_clients: set[WebSocket] = set()
    live_current: dict[str, Any] = {
        "connected": False,
        "connection_status": "manual_match_required",
        "phase": "Waiting for live source",
        "source_note": "Enter a live match ID or enable automatic discovery with your SteamID3/account ID.",
        "players": [],
        "enemy_players": [],
        "players_count": 0,
        "items_feed_present": False,
        "analysis": {"threats": [], "recommendations": [], "phase_plan": {"early": [], "mid": [], "late": []}},
    }
    live_settings: dict[str, Any] = {"auto_detect": False, "account_id": None, "performance_mode": "balanced"}
    live_task: asyncio.Task[None] | None = None
    auto_detection_task: asyncio.Task[None] | None = None
    refresh_advice = None
    local_builds = {}
    slot_heroes = {}
    recovery = Recovery(db_path)
    local_context = {}
    sale_evidence = {}
    last_board = None
    pending_lineup = {}
    local_changes = {}
    local_clear = asyncio.Event()
    limited_until = 0.0
    watch_checked = None
    log_ready = False
    game_running = None
    game_events = asyncio.Queue()
    launch_changed = asyncio.Event()

    patch_lock = asyncio.Lock()
    patch_status = {}
    coach_patch = {}

    def refresh_guide(patch):
        coach_patch.update(affected=patch.get("affected", []), retired=patch.get("retired", []),
                           removed=patch.get("removed", []), records=dict.fromkeys(patch.get("records", {})))
    patch_task = None
    patch_pending = asyncio.Event()

    def snapshot():
        return {**live_current, "recovery": recovery.summary(), "recovery_warning": recovery.warning, "patch_status": dict(patch_status), "log_ready": log_ready, "watch_checked": watch_checked, "game_running": game_running, "auto_detect": live_settings["auto_detect"],
                "account_saved": bool(live_settings.get("account_id"))}

    async def refresh_catalog(manual=False):
        if manual and patch_lock.locked():
            raise HTTPException(409, "A catalog update is already running.")
        async with patch_lock:
            build = await asyncio.to_thread(patches.installed_build)
            state = patches.read_status(db_path)
            patch_status.update(state, build=build, checking=False)
            if not manual and (game_running is not False or not patches.due(build, state)):
                await publish_live()
                return
            patch_status.update(checking=True)
            await publish_live()
            state.update(attempt=time(), attempt_build=build)
            try:
                heroes = await client.fetch_heroes()
                items = await fetch_catalog()
                patch = await asyncio.to_thread(patches.guide_patch, heroes, items)
                if not manual and (game_running is not False or build != await asyncio.to_thread(patches.installed_build)):
                    return
                success = dict(state, synced_build=build, success=time(), version=APP_VERSION,
                               changed=len(patch["records"]), removed=len(patch["removed"]),
                               affected=len(patch["affected"])+len(patch["retired"]), failed=False)
                summary = await asyncio.to_thread(store_assets, heroes, items, db_path, patch, success)
                patch_status.update(success)
                refresh_guide(patch)
                del heroes, items, patch
                if game_running is False:
                    # Release cycles holding multi-megabyte HTTP buffers once per catalog sync.
                    import gc
                    await asyncio.to_thread(gc.collect)
            except Exception as exc:
                state.update(failed=True, backoff=max(1800, getattr(exc, "retry_after", None) or 0))
                patch_status.update(state)
                patches.save_attempt(db_path, state)
                if manual:
                    raise HTTPException(503, "Catalog unavailable or incomplete. Your previous data was kept.") from exc
                return
            finally:
                patch_status["checking"] = False
                await publish_live()
            if live_settings.get("local_only") and local_builds:
                await publish_local()
            return {"ok": True, **summary}

    async def drain_checks():
        while patch_pending.is_set():
            patch_pending.clear()
            await refresh_catalog()

    def check_build():
        nonlocal patch_task
        if getattr(sys, "frozen", False):
            patch_pending.set()
            if patch_task is None or patch_task.done():
                patch_task = asyncio.create_task(drain_checks())

    async def game_monitor():
        nonlocal game_running
        while True:
            value = await game_events.get()
            if value is BUILD_CHANGED:
                check_build()
                continue
            if game_running != value:
                game_running = value
                check_build()
                if value is False and live_settings.get("local_only"):
                    local_clear.set()
                launch_changed.set()
                await publish_live()

    previous = {}
    publish_lock = asyncio.Lock()

    async def publish_live(force: bool = False) -> None:
        nonlocal previous
        async with publish_lock:
            current = snapshot()
            if current == previous and not force:
                return
            if force or previous.keys() - current.keys():
                frame = current
            else:
                delta = {k: v for k, v in current.items()
                         if k != "enemy_players" and previous.get(k) != v}
                frame = {"delta": delta}
                old = {p["account_id"]: p for p in previous.get("players", [])}
                players = current.get("players", [])
                if "players" in delta and old.keys() == {p["account_id"] for p in players}:
                    del delta["players"]
                    frame["changes"] = [p for p in players if old[p["account_id"]] != p]
            previous = current
            if not live_clients:
                return
            data = json.dumps(frame, separators=(",", ":"))
            for websocket in list(live_clients):
                try:
                    await asyncio.wait_for(websocket.send_text(data), timeout=2)
                    record_websocket_send()
                except Exception:
                    live_clients.discard(websocket)
                    try:
                        await websocket.close(code=1013)
                    except RuntimeError:
                        pass

    async def run_live_match(match_id: int, local_account_id: int | None, enemy_team: int | None = None, *, discovered=False, local_log=False) -> None:
        nonlocal refresh_advice, limited_until
        live_current.clear()
        live_current.update({
            "connected": False,
            "connection_status": "connecting",
            "phase": "Connecting to live match",
            "match_id": match_id,
            "discovered": discovered,
            "local_log": local_log,
            "source": "deadlock_api_live_demo_sse",
            "source_note": "Opening a live broadcast stream. Public spectator data can lag the game.",
            "players": [],
            "enemy_players": [],
            "players_count": 0,
            "items_feed_present": False,
            "analysis": {"threats": [], "recommendations": [], "phase_plan": {"early": [], "mid": [], "late": []}},
        })
        await publish_live(force=True)
        try:
            with get_db(db_path) as conn:
                heroes, hero_classes, items, item_classes = load_lookup_maps(conn)
            fill_live_ids(heroes, hero_classes, items, item_classes)
            catalog = list(item_classes.values())
            roster = {}
            entities = {}
            timeline = []
            signature = None
            ranked = []
            changed = asyncio.Event()
            first_change = 0.0

            def ingest(row):
                nonlocal first_change
                patch = player_patch(row, heroes, items)
                entity = row.get("entity_index")
                account = row.get("m_unEconAccountID") or entities.get(entity)
                if not patch or not account:
                    return
                if entity is not None:
                    entities[entity] = account
                if account not in roster:
                    if patch.get("team") is None or len(roster) >= 12:
                        return
                    roster[account] = {"account_id": account, "is_local": account == local_account_id}
                player = roster[account]
                if all(player.get(k) == v for k, v in patch.items()):
                    return
                hero = patch.get("hero_name", player.get("hero_name", "Player"))
                events = []
                for key, label in (("kills", "Kills"), ("deaths", "Deaths")):
                    if key in player and patch.get(key, 0) > player[key]:
                        events.append(f"{label} increased to {patch[key]}")
                if "active_items" in player and "active_items" in patch:
                    old, new = player["active_items"], patch["active_items"]
                    events.extend(coach.inventory_events(old, new))
                for event in events:
                    timeline.insert(0, {"time": utc_now_iso(), "hero": hero, "event": event})
                del timeline[60:]
                player.update(patch)
                if not changed.is_set():
                    first_change = perf_counter()
                    changed.set()

            async def flush():
                nonlocal signature, ranked
                changed.clear()
                started = first_change
                players = sorted(roster.values(), key=lambda p: (p["team"], p["account_id"]))
                for p in players:
                    p["is_local"] = p["account_id"] == live_settings.get("account_id")
                local = next((p for p in players if p["is_local"]), None)
                local_team = local["team"] if local else None
                target = enemy_team if enemy_team is not None else (1 - local_team if local_team is not None else None)
                enemies = [p for p in players if p["team"] == target]
                inputs = tuple((p.get("hero_name"), p.get("kills", 0) >= 8,
                                p.get("hero_healing", 0) >= 8000,
                                tuple(sorted(i["class_name"] for i in p.get("active_items", []))))
                               for p in enemies)
                buyer = local if local_team != target else None
                owned = frozenset(i["class_name"] for i in (buyer or {}).get("active_items", []))
                focus = live_settings.get("build_focus", "balanced")
                buyer_id = (buyer or {}).get("hero_id")
                key = (inputs, owned, focus, buyer_id, patch_status.get("success"))
                if signature != key:
                    live_current["analysis"], ranked = measure("recommendation", lambda: score_live(
                        enemies, catalog, owned, coach.build_preference(buyer_id, owned, focus)))
                    analysis = live_current["analysis"]
                    analysis["coach"] = coach.phase_advice(analysis, enemies, buyer_id, owned, focus, coach_patch)
                    signature = key
                live_current["stage"], live_current["stage_source"] = coach.phase_hint(enemies)
                live_current["purchase"] = purchase_options(ranked, buyer)
                live_current.update(connected=True, waiting_for_relay=False, connection_status="in_match", phase="Spectator broadcast",
                                    local_team=local_team, enemy_team=target, players=[dict(p) for p in players],
                                    enemy_players=[dict(p) for p in enemies], players_count=len(players),
                                    items_feed_present=any("active_items" in p for p in players),
                                    timeline=timeline.copy(), stale=False)
                await publish_live()
                record_duration("event_to_websocket", (perf_counter() - started) * 1000)

            async def fetch_missing_names():
                await asyncio.sleep(0.5)  # Batch initial players, including small custom rosters.
                missing = [p.copy() for p in roster.values() if not p.get("player_name")]
                if missing:
                    await resolve_names(missing)
                    for entry in missing:
                        player = roster[entry["account_id"]]
                        if not player.get("player_name"):
                            player["player_name"] = entry["player_name"]
                    request_refresh()

            names_task = None

            async def deliver():
                nonlocal names_task
                while True:
                    await changed.wait()
                    await asyncio.sleep(0.15)
                    await flush()
                    if roster and (names_task is None or names_task.done()) and any(
                        not p.get("player_name") for p in roster.values()
                    ):
                        names_task = asyncio.create_task(fetch_missing_names())

            def request_refresh():
                nonlocal first_change
                if roster and not changed.is_set():
                    first_change = perf_counter()
                    changed.set()

            refresh_advice = request_refresh
            sender = asyncio.create_task(deliver())
            try:
                async for row in stream_live_table(match_id):
                    if "relay_status" in row:
                        if not roster:
                            live_current["phase"] = "Spectator request pending. Waiting for Valve to send player data."
                            live_current["waiting_for_relay"] = True
                            await publish_live()
                        continue
                    measure("event_processing", lambda: ingest(row))
            finally:
                refresh_advice = None
                if names_task:
                    names_task.cancel()
                    await asyncio.gather(names_task, return_exceptions=True)
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)
                if changed.is_set() and not asyncio.current_task().cancelling():
                    await flush()
            live_current.update({"connected": False, "connection_status": "match_ended", "phase": "Live broadcast ended", "stale": True})
            await publish_live(force=True)
        except asyncio.CancelledError:
            raise
        except (RelayUnavailable, LiveRateLimit) as exc:
            note = str(exc)
            limited = isinstance(exc, LiveRateLimit)
            if limited:
                limited_until = monotonic() + exc.seconds
            live_current.update(connected=False, connection_status="rate_limited" if limited else "relay_unavailable", stale=True,
                                source_note=note + " Checking the public roster.")
            await publish_live(force=True)
            if live_current.get("players"):
                live_current["source_note"] = note + " Showing the last received data."
            else:
                try:
                    matches = await asyncio.wait_for(client.fetch_active_matches(), timeout=5)
                    match = next((m for m in matches if str(m.get("match_id")) == str(match_id)), {})
                    seen = set()
                    players = []
                    for entry in match.get("players") or []:
                        account, team = entry.get("account_id"), entry.get("team")
                        if not account or account in seen or team not in (0, 1):
                            continue
                        seen.add(account)
                        player = player_patch({"m_iTeamNum": team + 2, "m_nHeroID": entry.get("hero_id")},
                                              heroes, items)
                        players.append(dict(player, account_id=account))
                    if players:
                        await resolve_names(players)
                        for player in players:
                            player["is_local"] = player["account_id"] == live_settings.get("account_id")
                        target = enemy_team
                        if target is None:
                            target = next((1 - p["team"] for p in players if p["is_local"]), None)
                        live_current.update(players=players, players_count=len(players), enemy_team=target,
                                            enemy_players=[p for p in players if p["team"] == target],
                                            source="watch_snapshot", phase="Roster snapshot",
                                            source_note=note + " Watch roster only. Stats and items are unavailable.")
                    else:
                        live_current["source_note"] = note + " No public roster found. Pick enemies in Live Draft."
                except (DeadlockAPIError, asyncio.TimeoutError, ValueError, TypeError, AttributeError):
                    live_current["source_note"] = note + " Public roster unavailable. Use Live Draft."
            await publish_live(force=True)
        except LiveTrackingError as exc:
            live_current.update({"connected": False, "connection_status": "source_error", "source_note": str(exc), "stale": True})
            await publish_live(force=True)
        except Exception as exc:
            live_current.update({
                "connected": False,
                "connection_status": "source_error",
                "source_note": f"Live tracking stopped unexpectedly: {type(exc).__name__}: {exc}",
                "stale": True,
            })
            await publish_live(force=True)

    def reset_local():
        nonlocal last_board
        if live_settings.get("local_only"):
            recovery.clear()
        last_board = None
        local_builds.clear()
        slot_heroes.clear()
        pending_lineup.clear()
        sale_evidence.clear()
        local_context.clear()
        local_changes.clear()

    def local_pairs(missing, uncertain):
        result = {}
        for hero, keys in local_builds.items():
            if hero <= 0 or len(keys) < 2:
                continue
            excluded = set(missing.get(str(hero), ())).union(uncertain.get(str(hero), ()))
            if pair := combination(keys, excluded, coach_patch):
                result[hero] = pair
        return result

    async def publish_local(missing=None, inferred=None, uncertain=None, correction=None):
        pairs = local_pairs(live_current.get("missing", {}) if missing is None else missing,
                            live_current.get("uncertain", {}) if uncertain is None else uncertain)
        with get_db(db_path) as conn:
            team = local_context.get("team", 1)
            owned = local_context.get("owned", ())
            focus = coach.build_preference(local_context.get("hero"), owned, live_settings["build_focus"])
            players, analysis, ranked = measure("local_recommendation", lambda: analyze_local(
                conn, local_builds, focus, owned, team, pairs))
        for player in players:
            player["new_items"] = local_changes.get(player["hero_id"], [])
        if players:
            analysis["coach"] = coach.phase_advice(analysis, players, local_context.get("hero"),
                                                   local_context.get("owned", []), live_settings["build_focus"], coach_patch)
        stage, source = coach.phase_hint(players)
        if correction:
            # A corrected observation is not evidence of a sale or a purchase.
            hero, old, key = correction
            label = next(p["hero_name"] for p in players if p["hero_id"] == hero)
            event = f"Corrected {coach.recipes()[old][1]} → {coach.recipes()[key][1]}"
            timeline = ([dict(hero=label, event=event, time=utc_now_iso())] + live_current.get("timeline", []))[:60]
        else:
            timeline = coach.local_timeline(live_current, players, inferred)
        if missing is None:
            missing = {k: [v for v in values if v in local_builds[int(k)]]
                       for k, values in live_current.get("missing", {}).items() if int(k) in local_builds}
        if uncertain is None:
            uncertain = {}
            for hero, keys in local_builds.items():
                flagged = live_current.get("uncertain", {}).get(str(hero), [])
                if retained := [k for k in flagged if k in keys]:
                    uncertain[str(hero)] = retained
        live_current.clear()
        live_current.update(uncertain=uncertain, missing=missing, stage=stage, stage_source=source, timeline=timeline, connection_status="local_game", connected=False, source="local_game",
                            players=players, players_count=len(players), enemy_team=team, enemy_players=players,
                            local_context=dict(local_context), analysis=analysis,
                            prices=[{"name": i["name"], "cost": i["cost"], "class_name": i["class_name"],
                                     "credit": i.get("credit", 0)} for i in ranked if i.get("cost")],
                            source_note="Local observations only. No spectator or Watch requests.")
        recovery.save(local_builds, slot_heroes, local_context, live_current, last_board)
        await publish_live()

    async def local_loop():
        nonlocal log_ready
        queue = asyncio.Queue()
        last_team = None
        def receive(team):
            nonlocal last_team
            if team != last_team or not team:
                last_team = team
                queue.put_nowait(team)
        try:
            with watch_log(lambda _: None, on_lineup=receive) as ready:
                log_ready = ready
                local_clear.clear()
                await publish_live()
                while True:
                    reset = asyncio.create_task(local_clear.wait())
                    update = asyncio.create_task(queue.get())
                    try:
                        await asyncio.wait((reset, update), return_when=asyncio.FIRST_COMPLETED)
                        team = () if reset.done() else update.result()
                    finally:
                        reset.cancel()
                        update.cancel()
                        await asyncio.gather(reset, update, return_exceptions=True)
                    if local_clear.is_set():
                        local_clear.clear()
                        last_team = None
                    slot_heroes.clear()
                    pending_lineup.clear()
                    sale_evidence.clear()
                    new = {hero: local_builds.get(hero, []) for hero in team}
                    if new != local_builds or (not team and (local_context or recovery.pending)):
                        if not team:
                            if recovery.pending:
                                recovery.clear()
                            local_context.clear()
                        local_changes.clear()
                        local_builds.clear()
                        local_builds.update(new)
                        await publish_local()
        finally:
            log_ready = False

    async def auto_detect_loop(manual=None, last_match_id=None) -> None:
        nonlocal log_ready
        if manual is not None:
            await asyncio.shield(manual)
        pending = []

        def found(match_id):
            pending[:] = [match_id]
            launch_changed.set()

        try:
            with watch_log(found) as ready:
                log_ready = ready
                await discover(pending, last_match_id)
        finally:
            log_ready = False

    async def discover(pending, last_match_id):
        nonlocal live_task, watch_checked
        while live_settings.get("auto_detect") and live_settings.get("account_id"):
            launch_changed.clear()
            if game_running is False:
                pending.clear()
                live_current.clear()
                live_current.update(connected=False, connection_status="auto_detection_game_closed",
                                    source_note="Launch Deadlock to resume automatic match discovery.",
                                    players=[], enemy_players=[], players_count=0, analysis={})
                await publish_live(force=True)
                await launch_changed.wait()
                continue
            account_id = int(live_settings["account_id"])
            try:
                if not pending:
                    active = await client.fetch_active_matches(account_id=account_id)
                    watch_checked = utc_now_iso()
                    if game_running is False:
                        continue
                local_log = bool(pending)
                match = {"match_id": pending[-1]} if local_log else next((
                    candidate for candidate in active if any(
                        int(player.get("account_id", -1) or -1) == account_id
                        for player in candidate.get("players", [])
                    )), None)
                if local_log and pending[-1] == last_match_id:
                    pending.clear()
                    continue
                if match and match.get("match_id") and int(match["match_id"]) != last_match_id:
                    if monotonic() < limited_until:
                        live_current.clear()
                        live_current.update(connection_status="rate_limited", connected=False, stale=True,
                                            source_note="Match found. Waiting for the live API cooldown.", local_log=local_log,
                                            match_id=int(match["match_id"]), players=[], enemy_players=[],
                                            players_count=0, analysis={}, source="watch", discovered=True)
                        await publish_live()
                        try:
                            await asyncio.wait_for(launch_changed.wait(), timeout=min(20, limited_until - monotonic()))
                        except asyncio.TimeoutError:
                            pass
                        continue
                    last_match_id = int(match["match_id"])
                    pending.clear()
                    live_task = asyncio.create_task(run_live_match(last_match_id, account_id, discovered=True, local_log=local_log))
                    await asyncio.shield(live_task)
                    if pending:
                        continue
                elif live_current.get("connection_status") in ("source_error", "relay_unavailable", "rate_limited"):
                    await publish_live()  # Retain the last error while looking for a different match.
                elif match and match.get("match_id"):
                    live_current.update({
                        "connection_status": "match_ended",
                        "source_note": "The active-match index still lists the last tracked match. Enter a new match ID if the index is stale.",
                    })
                    await publish_live()
                else:
                    live_current.clear()
                    live_current.update({
                        "players": [], "enemy_players": [], "players_count": 0, "analysis": {},
                        "connected": False,
                        "connection_status": "auto_detection_waiting",
                        "phase": "Waiting for active match",
                        "source_note": "The public active-match index covers only its top 200 watch-tab matches. If your match is not listed, enter its match ID below.",
                    })
                    await publish_live()
            except asyncio.CancelledError:
                raise
            except (DeadlockAPIError, ValueError, TypeError) as exc:
                live_current.update({"connection_status": "auto_detection_error", "source_note": f"Match discovery failed: {exc}"})
                await publish_live()
            try:
                await asyncio.wait_for(launch_changed.wait(), timeout=20)
            except asyncio.TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal auto_detection_task, game_running
        init_db(db_path)
        seed_baseline_data(db_path)
        with get_db(db_path) as conn:
            try:
                saved = json.loads(get_meta(conn, "live_settings_json", "{}") or "{}")
            except (TypeError, ValueError):
                saved = {}
        live_settings.update({
            "local_only": bool(saved.get("local_only")),
            "auto_detect": bool(saved.get("auto_detect")),
            "account_id": saved.get("account_id"),
            "build_focus": saved.get("build_focus", "balanced"),
            "performance_mode": saved.get("performance_mode", "balanced"),
        })
        with watch_deadlock(game_events.put_nowait):
            try:
                game_running = await asyncio.wait_for(game_events.get(), timeout=2)
            except asyncio.TimeoutError:
                game_running = None
            monitor = asyncio.create_task(game_monitor())
            patch_status.update(patches.read_status(db_path))
            with get_db(db_path) as conn:
                refresh_guide(json.loads(get_meta(conn, "guide_patch", "{}")))
            check_build()
            if live_settings.get("local_only"):
                recovery.load()
                await publish_local()
                auto_detection_task = asyncio.create_task(local_loop())
            elif live_settings["auto_detect"] and live_settings["account_id"]:
                auto_detection_task = asyncio.create_task(auto_detect_loop())
            try:
                yield
            finally:
                tasks = [task for task in (monitor, auto_detection_task, live_task, patch_task) if task]
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="Verified Deadlock match analyzer and counter-buy recommendation companion.",
        lifespan=lifespan,
    )
    # Tauri serves the bundled UI from its app origin and calls the loopback
    # backend. The normal browser dashboard remains same-origin.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://tauri.localhost", "tauri://localhost"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    # Ensure DB exists even if routes are invoked before lifespan (e.g., certain test setups)
    init_db(db_path)
    seed_baseline_data(db_path)

    # --- Health & Status ---

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        with get_db(db_path) as conn:
            hero_count = conn.execute("SELECT COUNT(*) FROM heroes").fetchone()[0]
            item_count, counter_count = conn.execute(
                f"SELECT COUNT(*), COUNT(NULLIF(counter_tags_json, '{{}}')) FROM items WHERE {SHOP_WHERE}",
                tuple(SEASONAL_NAMES),
            ).fetchone()
            match_count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
            draft_count = conn.execute("SELECT COUNT(*) FROM saved_drafts").fetchone()[0]
            data_source = get_meta(conn, "data_source", "verified_baseline")
            last_sync_at = get_meta(conn, "last_sync_at")
            seeded_at = get_meta(conn, "seeded_at")

        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "status": "ok",
            "git": None if getattr(sys, "frozen", False) else get_local_git_info(),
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
                    "phase": "Available",
                    "name": "Match Analyzer + Manual Live Draft",
                    "status": "ready",
                    "notes": "Uses verified deadlock-api.com match metadata or instant manual hero/item picks.",
                },
                {
                    "phase": "Next",
                    "name": "Public live-demo stream",
                    "status": "available_best_effort",
                    "notes": "Match ID starts event-driven SSE from the public API. Automatic discovery uses an opt-in 20-second lookup of the top-200 active-match index.",
                },
                {
                    "phase": "Desktop",
                    "name": "Tauri companion and optional overlay",
                    "status": "implementation_started",
                    "notes": "Tauri Windows executable, NSIS setup, and MSI build successfully; runtime window and live-match validation remain.",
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
        return await refresh_catalog(manual=True)

    @app.get("/api/guide-patch")
    def guide_update():
        with get_db(db_path) as conn:
            patch = json.loads(get_meta(conn, "guide_patch", "{}"))
        return patch if patch.get("version") == APP_VERSION else {}

    # --- GitHub Auto-Updater ---

    if not getattr(sys, "frozen", False):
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
        heroes = [row_to_hero(r) for r in rows]
        ids = {code: int(k) for k, (code, name) in asset_index()["heroes"].items()}
        for hero in heroes:
            if not hero.get("external_id"):
                hero["external_id"] = ids.get(hero["class_name"])
        return {"heroes": heroes}

    @app.get("/api/items")
    def api_list_items(
        slot_type: str = Query(default="", max_length=20),
        counters_only: bool = Query(default=False),
        threats_only: bool = Query(default=False),
        search: str = Query(default="", max_length=60),
    ) -> dict[str, Any]:
        clauses = [SHOP_WHERE]
        params: list[Any] = list(SEASONAL_NAMES)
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

    @app.get("/api/recent-matches")
    async def recent_matches():
        account = live_settings.get("account_id")
        if not account:
            raise HTTPException(400, "Save your numeric account ID in Live Companion first.")
        try:
            history = await client.fetch_history(int(account))
        except DeadlockAPIError as exc:
            raise HTTPException(exc.status_code, "Match history is unavailable. Try again later.") from exc
        heroes = asset_index()["heroes"]
        return {"matches": [dict(match_id=m["match_id"], hero_id=m.get("hero_id"),
            hero_name=heroes.get(str(m.get("hero_id")), ["", "Unlisted hero"])[1],
            kills=m.get("player_kills"), deaths=m.get("player_deaths"), assists=m.get("player_assists"),
            enemy_team=1 - m["player_team"], start_time=m.get("start_time"))
            for m in history[:20] if m.get("match_id") and m.get("player_team") in (0, 1)]}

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
                fill_live_ids(h_ext, h_cls, i_ext, i_cls)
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
            fill_live_ids(h_ext, h_cls, i_ext, i_cls)
            parsed = parse_match_metadata(raw_metadata, h_ext, h_cls, i_ext, i_cls)
            catalog_items = [row_to_item(r) for r in conn.execute("SELECT * FROM items").fetchall()]

        if match_id != DEMO_MATCH_ID:
            await resolve_names([p for team in parsed["teams"].values() for p in team["players"]])
        enemy_players = parsed["teams"][str(enemy_team)]["players"]
        analysis = measure("recommendation", lambda: recommend_counter_items(
            enemy_players=enemy_players,
            catalog_items=catalog_items,
            build_focus=build_focus,
            max_cost=max_cost,
        ))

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

    # --- Provider-neutral live companion stream ---

    @app.get("/api/live")
    def api_live_snapshot() -> dict[str, Any]:
        return snapshot()

    @app.get("/api/live/settings")
    def api_get_live_settings() -> dict[str, Any]:
        return dict(live_settings)

    @app.post("/api/live/settings")
    async def api_set_live_settings(payload: LiveSettingsRequest) -> dict[str, Any]:
        nonlocal auto_detection_task, live_task
        if payload.auto_detect and payload.account_id is None:
            raise HTTPException(status_code=400, detail={"error": "Enter your SteamID3/account ID to enable automatic match discovery."})
        if live_settings.get("local_only") and payload.auto_detect:
            await api_stop_live_tracking()
        restart_discovery = payload.auto_detect != live_settings["auto_detect"] or (payload.auto_detect and payload.account_id != live_settings["account_id"])
        live_settings.update({
            "auto_detect": payload.auto_detect,
            "account_id": payload.account_id,
            "performance_mode": payload.performance_mode,
            "build_focus": payload.build_focus,
        })
        with get_db(db_path) as conn:
            set_meta(conn, "live_settings_json", json.dumps(live_settings))
        if live_settings.get("local_only"):
            await publish_local()
            return dict(live_settings)
        if refresh_advice:
            refresh_advice()
        if not restart_discovery:
            await publish_live()
            return dict(live_settings)
        if auto_detection_task and not auto_detection_task.done():
            auto_detection_task.cancel()
            await asyncio.gather(auto_detection_task, return_exceptions=True)
        if payload.auto_detect and live_task and not live_task.done():
            live_task.cancel()
            await asyncio.gather(live_task, return_exceptions=True)
            live_task = None
        auto_detection_task = asyncio.create_task(auto_detect_loop()) if payload.auto_detect else None
        if not payload.auto_detect and live_current.get("connection_status", "").startswith("auto_detection"):
            live_current.update({"connection_status": "manual_match_required", "source_note": "Automatic discovery is off. Enter a live match ID to connect."})
            await publish_live()
        return dict(live_settings)

    @app.get("/api/live/custom-match")
    async def custom_match(party_id: int = Query(..., gt=0, le=9223372036854775807)):
        try:
            match_id = await asyncio.wait_for(client.custom_match_id(party_id), timeout=8)
        except (DeadlockAPIError, asyncio.TimeoutError) as exc:
            raise HTTPException(502, detail={"error": "Party lookup unavailable. Enter the live match ID directly."}) from exc
        if not match_id:
            raise HTTPException(404, detail={"error": "No match found for this party. Check that the game has started."})
        return {"match_id": match_id}

    @app.post("/api/live/connect")
    async def api_connect_live_match(payload: LiveConnectRequest) -> dict[str, Any]:
        nonlocal live_task, auto_detection_task
        if live_task and not live_task.done() and live_current.get("match_id") == payload.match_id and live_current.get("connection_status") == "connecting":
            raise HTTPException(409, detail={"error": "Already connecting to this match. Wait for the relay."})
        remaining = limited_until - monotonic()
        if remaining > 0:
            raise HTTPException(429, detail={"error": f"Live API cooldown. Wait {int(remaining) + 1}s before retrying."})
        enabled = live_settings["auto_detect"] if payload.auto_detect is None else payload.auto_detect
        account = payload.account_id if "account_id" in payload.model_fields_set else live_settings.get("account_id")
        if enabled and not account:
            raise HTTPException(400, detail={"error": "Enter an account ID or turn off automatic discovery."})
        if live_task and not live_task.done():
            live_task.cancel()
            await asyncio.gather(live_task, return_exceptions=True)
        if auto_detection_task and not auto_detection_task.done():
            auto_detection_task.cancel()
            await asyncio.gather(auto_detection_task, return_exceptions=True)
        if live_settings.get("local_only"):
            reset_local()
        live_settings["local_only"] = False
        live_settings["auto_detect"] = enabled
        if "account_id" in payload.model_fields_set:
            live_settings["account_id"] = payload.account_id
        with get_db(db_path) as conn:
            set_meta(conn, "live_settings_json", json.dumps(live_settings))
        auto_detection_task = None
        local_account_id = live_settings.get("account_id")
        live_task = asyncio.create_task(run_live_match(payload.match_id, local_account_id, payload.enemy_team))
        if enabled:
            auto_detection_task = asyncio.create_task(auto_detect_loop(live_task, payload.match_id))
        return {"started": True, "match_id": payload.match_id, "auto_detect": enabled}

    @app.delete("/api/live")
    async def api_stop_live_tracking() -> dict[str, Any]:
        nonlocal live_task, auto_detection_task
        if live_task and not live_task.done():
            live_task.cancel()
            await asyncio.gather(live_task, return_exceptions=True)
        if auto_detection_task and not auto_detection_task.done():
            auto_detection_task.cancel()
            await asyncio.gather(auto_detection_task, return_exceptions=True)
        live_task = None
        auto_detection_task = None
        live_settings["auto_detect"] = False
        reset_local()
        live_settings["local_only"] = False
        with get_db(db_path) as conn:
            set_meta(conn, "live_settings_json", json.dumps(live_settings))
        live_current.clear()
        live_current.update({
            "analysis": {},
            "connected": False,
            "connection_status": "manual_match_required",
            "phase": "Tracking stopped",
            "source_note": "Enter a live match ID or enable automatic match discovery.",
            "players": [],
            "enemy_players": [],
            "players_count": 0,
        })
        await publish_live(force=True)
        return {"stopped": True}

    @app.get("/api/live/local/heroes")
    def local_heroes():
        return [{"id": int(key), "name": pair[1]} for key, pair in asset_index()["heroes"].items()
                if key in asset_index().get("kits", {})]

    @app.post("/api/live/local")
    async def local_start():
        nonlocal auto_detection_task
        await api_stop_live_tracking()
        live_settings["local_only"] = True
        with get_db(db_path) as conn:
            set_meta(conn, "live_settings_json", json.dumps(live_settings))
        await publish_local()
        auto_detection_task = asyncio.create_task(local_loop())
        return {"local_only": True}

    async def update_confidence(missing, uncertain):
        prior = {p["hero_id"]: p["combination"] for p in live_current.get("players", []) if p.get("combination")}
        if prior != local_pairs(missing, uncertain):
            await publish_local(missing, uncertain=uncertain)
            return {"updated": True}
        live_current.update(missing=missing, uncertain=uncertain)
        recovery.save(local_builds, slot_heroes, local_context, live_current, last_board)
        await publish_live()
        return {"updated": False}

    @app.post("/api/live/recovery")
    async def recover(payload: Decision):
        nonlocal last_board
        saved = recovery.pending
        if not live_settings.get("local_only") or local_builds or not saved or payload.token != recovery.token:
            raise HTTPException(409, "This save is no longer available.")
        if payload.action == "discard" or not saved.fresh():
            recovery.clear()
            await publish_live()
            if payload.action == "resume":
                raise HTTPException(409, "This save expired. Scan a new scoreboard.")
            return {"resumed": False}
        match = saved.match
        recovery.pending = None
        local_builds.update(match.builds)
        slot_heroes.update(match.slots)
        local_context.update(match.context.model_dump(exclude_unset=True, exclude_none=True))
        local_context.update(session=f"local-{uuid4().hex}", restored=True)
        last_board = (local_context["session"], (match.frame, match.context.side, match.context.hero))
        live_current["timeline"] = [event.model_dump() for event in match.timeline]
        await publish_local(match.missing, uncertain=match.uncertain)
        return {"resumed": True}

    @app.post("/api/live/scoreboard")
    async def scoreboard(payload: Scoreboard):
        nonlocal last_board
        if not live_settings.get("local_only"):
            raise HTTPException(409, "Start My Game before scanning.")
        index = asset_index()
        known = coach.recipes().keys()
        # Validate before collecting evidence or replacing any part of a roster.
        lineup = tuple(c.hero for c in sorted(payload.scans, key=lambda c: c.slot))
        if (len({c.slot for c in payload.scans}) != len(lineup)
                or any((c.hero and str(c.hero) not in index["heroes"]) or not set(c.items) <= known
                       for c in payload.scans)):
            raise HTTPException(400, "Invalid scoreboard. Scan again.")
        mine = payload.mine
        if mine and (str(mine.hero) not in index["heroes"] or not set(mine.items) <= known or mine.hero in lineup):
            raise HTTPException(400, "Check your hero and enemy side.")
        # Replaying the last screenshot must not undo manual corrections.
        # A different buyer or side is an intentional reinterpretation.
        frame_signature = (payload.frame_id, payload.side, mine.hero if mine else None)
        replace = payload.replace_roster
        if (payload.frame_id and payload.side and not replace and local_context.get("session")
                and last_board == (local_context["session"], frame_signature)):
            pending_lineup.clear()
            return {"updated": False, "duplicate": True}
        auto_reset = False
        if (not replace and payload.watched and payload.frame_id and payload.side
                and len(slot_heroes) == 6 and len(set(lineup)) == 6 and all(lineup)
                and all(str(h) in coach.plans() for h in lineup)
                and (payload.side == local_context.get("side") or mine)
                and len(set(lineup) - set(slot_heroes.values())) >= 4):
            signature = (payload.side, lineup, mine.hero if mine else None)
            now = monotonic()
            if (pending_lineup.get("signature") != signature or now > pending_lineup["until"]):
                pending_lineup.update(signature=signature, until=now+120, frame=payload.frame_id)
            if pending_lineup["frame"] == payload.frame_id:
                return {"updated": False, "confirm_lineup": True}
            replace = auto_reset = True
        pending_lineup.clear()
        if replace and (not payload.side or len({c.hero for c in payload.scans if c.hero}) != 6):
            raise HTTPException(409, "Replacement requires six identified enemies. Previous observations kept.")
        new = {} if replace else dict(local_builds)
        slots = {} if replace else dict(slot_heroes)
        evidence, inferred = {}, {}
        missing = {} if replace else dict(live_current.get("missing", {}))
        uncertain = {} if replace else dict(live_current.get("uncertain", {}))
        context = {} if replace else dict(local_context)
        context.pop("restored", None)
        if payload.side:
            if local_builds and context.get("side", payload.side) != payload.side:
                raise HTTPException(409, "Enemy side changed. Clear observations before scanning the other side.")
            context["side"] = payload.side
            if payload.team is not None:
                context["team"] = payload.team
            if payload.mine is None:
                context.pop("hero", None)
                context.pop("owned", None)
        if mine:
            if context.get("hero", mine.hero) != mine.hero and local_builds:
                raise HTTPException(409, "Your hero changed. Clear observations before starting a new match.")
            owned = list(dict.fromkeys(mine.items))
            if not mine.clear_grid:
                covered = coach.covered_items(owned)
                owned.extend(k for k in context.get("owned", ()) if k not in covered)
            context.update(hero=mine.hero, owned=sorted(owned[:12]))
        conflicts = sum(bool(card.hero and slots.get(card.slot, card.hero) != card.hero) for card in payload.scans)
        if conflicts >= 3 or (conflicts and payload.side):
            raise HTTPException(409, "Hero lineup differs. Previous roster kept. Check the side or use Replace from next scan.")
        if payload.side:
            same = not replace or (tuple(slot_heroes.get(i) for i in range(1, 7)) == lineup
                                   and payload.side == local_context.get("side")
                                   and context.get("hero") == local_context.get("hero"))
            context["session"] = (local_context.get("session") if same else None) or f"local-{uuid4().hex}"
        for card in payload.scans:
            # Unknown portraits stay in separate slots. A later clear portrait
            # promotes only that slot and keeps its previous observations.
            hero = slots.get(card.slot, card.hero or -card.slot)
            if card.hero and (card.hero != hero or any(h == hero and slot != card.slot for slot, h in slots.items())):
                continue
            if hero not in new and -card.slot not in new and len(new.keys() - {0}) >= 6:
                continue
            if hero > 0:
                slots[card.slot] = hero
            items = new.pop(-card.slot, [])
            # Keep all current matches. Only carry over older observations where
            # space remains and the catalog does not show a direct upgrade.
            current = list(dict.fromkeys(card.items))
            consumed = coach.covered_items(current)
            old = list(dict.fromkeys(new.get(hero, []) + items))
            keep = [key for key in old if key not in current and key not in consumed]
            # A pair of missing items needs a fourth independent reading and
            # three stable purchases. Larger gaps always need manual review.
            if (payload.side and payload.frame_id and card.hero and card.clear_grid and not card.review
                    and 1 <= len(keep) <= 2 and len(set(current).intersection(old)) >= len(keep)+1
                    and len(current) < 12 and slot_heroes.get(card.slot) == hero):
                key = (payload.side, card.slot, hero, frozenset(keep), frozenset(current))
                frames = sale_evidence.get(key, frozenset()) | {payload.frame_id}
                if len(frames) >= 2 + len(keep):
                    inferred[hero] = set(keep)
                    keep.clear()
                else:
                    evidence[key] = frames
            merged = current + keep[:12-len(current)]
            if payload.side:
                uncertain.pop(str(-card.slot), None)
                flagged = [key for key in current if key in card.review]
                if flagged:
                    uncertain[str(hero)] = flagged
                else:
                    uncertain.pop(str(hero), None)
            if payload.side and card.hero:
                missing[str(hero)] = [k for k in keep if k in merged]
            new[hero] = old if set(merged) == set(old) else merged
        sale_evidence.clear()
        sale_evidence.update(evidence)
        if replace:
            # Only discard stale assignments after the entire request validates.
            if slots != slot_heroes or context.get("session") != local_context.get("session"):
                live_current.clear()
                local_builds.clear()
                local_changes.clear()
            slot_heroes.clear()
        slot_heroes.update(slots)
        missing = {k: v for k, v in missing.items() if v and int(k) in new}
        if payload.side:
            last_board = (context["session"], frame_signature)
        if local_builds == new and context == local_context:
            if missing != live_current.get("missing", {}) or uncertain != live_current.get("uncertain", {}):
                return await update_confidence(missing, uncertain)
            return {"updated": False}
        local_context.clear()
        local_context.update(context)
        if local_builds != new:
            local_changes.clear()
            for hero, keys in new.items():
                previous_items = local_builds.get(hero)
                if previous_items is not None:
                    local_changes[hero] = [k for k in keys if k not in previous_items]
        local_builds.clear()
        # Preserve the visual scoreboard order when resolving a previously unnamed slot.
        ordered = [slot_heroes.get(i,-i) for i in range(1,7)]
        local_builds.update((i,new[i]) for i in ordered if i in new)
        local_builds.update(new)
        await publish_local(missing, inferred, uncertain)
        return {"updated": True, "auto_reset": auto_reset}

    @app.post("/api/live/owned")
    async def edit_owned(payload: OwnedEdit):
        owned = local_context.get("owned", [])
        if (not live_settings.get("local_only") or payload.session != local_context.get("session")
                or payload.hero != local_context.get("hero") or payload.expected != owned):
            raise HTTPException(409, "Inventory changed. Check the current items and try again.")
        updated = set(owned)
        if payload.remove is not None:
            if payload.remove not in updated:
                raise HTTPException(400, "Item is no longer in your inventory.")
            updated.remove(payload.remove)
        if payload.add is not None:
            if payload.add not in coach.standard_items() or payload.add in updated:
                raise HTTPException(400, "Choose a different standard item.")
            if len(updated) >= 12:
                raise HTTPException(400, "Inventory full. Select an item to replace.")
            updated.add(payload.add)
        if updated == set(owned):
            return {"updated": False}
        local_context["owned"] = sorted(updated)
        await publish_local()
        return {"updated": True}

    @app.post("/api/live/correct")
    async def correct_item(payload: ItemCorrection):
        hero, old, key = payload.hero, payload.item, payload.replacement
        flagged = live_current.get("uncertain", {}).get(str(hero), [])
        items = local_builds.get(hero, [])
        if (not live_settings.get("local_only") or payload.session != local_context.get("session")
                or old not in flagged or old not in items):
            raise HTTPException(409, "The roster changed. Review the latest scan.")
        if key != old and (key in items or key not in coach.standard_items()):
            raise HTTPException(400, "Choose a different standard item.")
        uncertain = dict(live_current["uncertain"])
        uncertain.pop(str(hero))
        if remaining := [k for k in flagged if k != old]:
            uncertain[str(hero)] = remaining
        if key == old:
            await update_confidence(live_current.get("missing", {}), uncertain)
        else:
            local_builds[hero] = [key if k == old else k for k in items]
            local_changes.clear()
            sale_evidence.clear()
            await publish_local(uncertain=uncertain, correction=(hero, old, key))
        return {"updated": True}

    @app.post("/api/live/observe")
    async def observe(payload: Observation):
        if not live_settings.get("local_only"):
            raise HTTPException(409, "Start My Game before applying a scan.")
        index = asset_index()
        requested = payload.roster if payload.roster is not None else [payload.hero]
        editing_slot = payload.roster is None and payload.hero < 0 and payload.hero in local_builds
        if not editing_slot and any(str(i) not in index["heroes"] for i in requested if i):
            raise HTTPException(400, "Unknown hero")
        if payload.roster is not None:
            slot_heroes.clear()
            new = {i: local_builds.get(i, []) for i in payload.roster if i}
        else:
            known = {v[0] for v in index["items"].values() if v[2] == "upgrade"}
            if any(key not in known for key in payload.items):
                raise HTTPException(400, "Unknown upgrade")
            new = dict(local_builds)
            if payload.hero <= 0 and not payload.items:
                new.pop(payload.hero, None)
            else:
                new[payload.hero] = list(dict.fromkeys(payload.items))
            if len([i for i in new if i]) > 6:
                raise HTTPException(400, "Clear old enemies before adding a seventh hero.")
        pending_lineup.clear()
        sale_evidence.clear()
        if new != local_builds or (payload.roster == [] and (local_context or recovery.pending)):
            if payload.roster == []:
                recovery.clear()
                local_context.clear()
            local_changes.clear()
            local_builds.clear()
            local_builds.update(new)
            await publish_local()
        return {"updated": True}

    @app.post("/api/reviews")
    async def save_review(request: ReviewRequest):
        enemies = live_current.get("enemy_players", [])
        if not enemies:
            raise HTTPException(409, "Track an enemy lineup first.")
        analysis = live_current.get("analysis") or {}
        plan = analysis.get("coach") or {}
        stage = request.stage or live_current.get("stage")
        local = live_current.get("local_context", {})
        buyer = next((p for p in live_current.get("players", []) if p.get("is_local")), {})
        owned = local.get("owned", [i["class_name"] for i in buyer.get("active_items", [])])
        names = {v[0]: v[1] for v in asset_index()["items"].values()}
        data = dict(stage=stage, hero=plan.get("hero"), match=live_current.get("match_id"),
                    wallet=request.wallet if local else buyer.get("wallet"),
                    owned=[names.get(k, k) for k in owned],
                    enemies=[dict(hero=p.get("hero_name"), items=[i["name"] for i in p.get("active_items", [])])
                             for p in enemies],
                    options=plan.get("options", {}).get(stage, []),
                    counters=[r["name"] for r in analysis.get("recommendations", [])],
                    timeline=live_current.get("timeline", [])[:60])
        with get_db(db_path) as conn:
            row = conn.execute("INSERT INTO match_reviews(saved_at,payload) VALUES (?,?)",
                               (utc_now_iso(), json.dumps(data)))
            return {"id": row.lastrowid}

    @app.get("/api/reviews")
    def reviews(before: int = Query(default=9223372036854775807, gt=0, le=9223372036854775807)):
        with get_db(db_path) as conn:
            rows = conn.execute("SELECT * FROM match_reviews WHERE id < ? ORDER BY id DESC LIMIT 11",
                                (before,)).fetchall()
        return {"reviews": [dict(id=r["id"], saved_at=r["saved_at"], **json.loads(r["payload"]))
                            for r in rows[:10]], "more": len(rows) > 10}

    @app.delete("/api/reviews/{review_id}")
    def delete_review(review_id: int):
        with get_db(db_path) as conn:
            conn.execute("DELETE FROM match_reviews WHERE id=?", (review_id,))
        return {"ok": True}

    @app.get("/api/performance")
    def api_performance_snapshot() -> dict[str, Any]:
        return performance_snapshot()

    @app.websocket("/ws/live")
    async def websocket_live_dashboard(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin", "")
        allowed_origins = {"http://tauri.localhost", "tauri://localhost", "http://127.0.0.1:8000", "http://localhost:8000"}
        if origin and origin not in allowed_origins:
            await websocket.close(code=1008, reason="Unsupported dashboard origin")
            return
        await websocket.accept()
        try:
            async with publish_lock:
                await websocket.send_json(snapshot())
                live_clients.add(websocket)
            record_websocket_send()
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            live_clients.discard(websocket)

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

        analysis = measure("recommendation", lambda: recommend_counter_items(
            enemy_players=enemy_players,
            catalog_items=all_items,
            build_focus=payload.build_focus,
            max_cost=payload.max_cost,
            limit=payload.limit,
        ))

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
        app.mount("/shop", StaticFiles(directory=str(FRONTEND_DIR / "shop")), name="shop")
        app.mount("/abilities", StaticFiles(directory=str(FRONTEND_DIR / "abilities")), name="abilities")
        app.mount("/portraits", StaticFiles(directory=str(FRONTEND_DIR / "portraits")), name="portraits")
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        def asset_handler(asset_name: str):
            def serve_asset() -> FileResponse:
                return FileResponse(str(FRONTEND_DIR / asset_name))
            return serve_asset

        for asset_name in ("inventory.js", "item-templates.json", "event-templates.json", "hud.js", "hud-templates.json", "live-state.js", "styles.css", "app.js", "overlay.html", "overlay.css", "overlay.js"):
            app.add_api_route(
                f"/{asset_name}",
                asset_handler(asset_name),
                methods=["GET"],
                include_in_schema=False,
            )

    return app


app = create_app()
