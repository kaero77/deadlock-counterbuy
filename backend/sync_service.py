"""Database seeding and live Deadlock API synchronization service."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from .config import TIER_COSTS
from .database import get_db, get_meta, row_to_hero, row_to_item, set_meta, utc_now_iso
from .deadlock_client import DeadlockAPIClient
from .seed_data import BASELINE_HEROES, BASELINE_ITEMS, DEMO_MATCH_ID, DEMO_MATCH_PAYLOAD


def _norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _clean_html(text: str) -> str:
    # Remove inline SVG icons embedded in Valve tooltip descriptions first
    cleaned = re.sub(r"<svg\b[^>]*>.*?</svg>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<br\s*/?>", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_description(raw_desc: Any) -> str:
    if isinstance(raw_desc, str):
        return _clean_html(raw_desc)
    if isinstance(raw_desc, dict):
        parts: list[str] = []
        for k in ("desc", "passive", "active"):
            val = raw_desc.get(k)
            if isinstance(val, str) and val.strip():
                text = _clean_html(val)
                if text:
                    parts.append(text)
        return " ".join(parts).strip()
    return ""


def _extract_icon_url(raw: dict[str, Any]) -> str:
    # Handle common v2 asset shapes safely
    for key in ("shop_image_webp", "shop_image", "image_webp", "image"):
        val = raw.get(key)
        if isinstance(val, str) and val.startswith("http"):
            return val
    images = raw.get("images")
    if isinstance(images, dict):
        for key in ("icon_hero_card_webp", "icon_hero_card", "icon_image_small_webp", "icon_image_small", "top_bar_image"):
            val = images.get(key)
            if isinstance(val, str) and val.startswith("http"):
                return val
    return ""


def _normalize_slot(raw_slot: Any) -> str:
    text = str(raw_slot or "").lower()
    if "weapon" in text:
        return "weapon"
    if "tech" in text or "spirit" in text:
        return "spirit"
    if "armor" in text or "vital" in text:
        return "vitality"
    return "vitality"


def _infer_threat_tags_from_properties(item_type: str, description: str, properties: dict[str, Any]) -> dict[str, float]:
    """Conservative, rule-based auto-tagging for synced shop items."""
    if item_type != "upgrade":
        return {}
    tags: dict[str, float] = {}
    desc_lower = description.lower()
    prop_keys = " ".join(k.lower() for k in properties.keys())
    # Health, healing reduction and anti-heal are not self-healing effects.
    sustain = re.search(r"\b(?:lifesteal|heals|heal yourself|health regen(?:eration)?)\b", desc_lower)
    if sustain or "lifesteal" in prop_keys or "bonushealthregen" in prop_keys:
        tags["healing_sustain"] = max(tags.get("healing_sustain", 0.0), 1.4)
    if "bullet damage" in desc_lower or "fire rate" in desc_lower or "weapon damage" in desc_lower:
        tags["bullet_dps"] = max(tags.get("bullet_dps", 0.0), 1.0)
    if "spirit power" in desc_lower or "spirit damage" in desc_lower:
        tags["spirit_burst"] = max(tags.get("spirit_burst", 0.0), 1.0)
    return tags


def seed_baseline_data(db_path: Path | None = None) -> dict[str, int]:
    """Idempotently populate verified offline baseline heroes, items, and demo match."""
    now = utc_now_iso()
    heroes_inserted = 0
    items_inserted = 0

    with get_db(db_path) as conn:
        if get_meta(conn, "patch_catalog"):
            return {"heroes_added": 0, "items_added": 0}
        for h in BASELINE_HEROES:
            existing = conn.execute("SELECT id FROM heroes WHERE class_name = ?", (h["class_name"],)).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO heroes (external_id, class_name, name, role_summary, icon_url, threat_tags_json, abilities_json, source, raw_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'verified_baseline', '{}', ?)
                """,
                (
                    None,
                    h["class_name"],
                    h["name"],
                    h["role_summary"],
                    "",
                    json.dumps(h["threat_tags"]),
                    "[]",
                    now,
                ),
            )
            heroes_inserted += 1

        for item in BASELINE_ITEMS:
            existing = conn.execute("SELECT id FROM items WHERE class_name = ?", (item["class_name"],)).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO items (
                    external_id, class_name, name, item_type, slot_type, tier, cost, is_active,
                    description, icon_url, counter_tags_json, threat_tags_json, buy_timing,
                    properties_json, source, raw_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', 'verified_baseline', '{}', ?)
                """,
                (
                    None,
                    item["class_name"],
                    item["name"],
                    item["item_type"],
                    item["slot_type"],
                    item.get("tier"),
                    item.get("cost"),
                    1 if item.get("is_active") else 0,
                    item["description"],
                    "",
                    json.dumps(item.get("counter_tags") or {}),
                    json.dumps(item.get("threat_tags") or {}),
                    item.get("buy_timing") or "",
                    now,
                ),
            )
            items_inserted += 1

        # Seed demo match if not yet stored
        existing_demo = conn.execute("SELECT match_id FROM matches WHERE match_id = ?", (DEMO_MATCH_ID,)).fetchone()
        if not existing_demo:
            from .counter_engine import parse_match_metadata

            h_ext, h_cls, i_ext, i_cls = load_lookup_maps(conn)
            parsed = parse_match_metadata(DEMO_MATCH_PAYLOAD, h_ext, h_cls, i_ext, i_cls)
            conn.execute(
                """
                INSERT INTO matches (match_id, fetched_at, source, duration_s, winning_team, start_time, raw_metadata_json, parsed_summary_json)
                VALUES (?, ?, 'demo_sample', ?, ?, ?, ?, ?)
                """,
                (
                    DEMO_MATCH_ID,
                    now,
                    parsed.get("duration_s"),
                    parsed.get("winning_team"),
                    parsed.get("start_time"),
                    json.dumps(DEMO_MATCH_PAYLOAD),
                    json.dumps(parsed),
                ),
            )

        if not get_meta(conn, "data_source"):
            set_meta(conn, "data_source", "verified_baseline")
        if not get_meta(conn, "seeded_at"):
            set_meta(conn, "seeded_at", now)

    return {"heroes_added": heroes_inserted, "items_added": items_inserted}


def load_lookup_maps(
    conn: sqlite3.Connection, *, observed=None,
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]], dict[int, dict[str, Any]], dict[str, dict[str, Any]]]:
    # Local scans use bundled kits and need only observed items and counter candidates.
    abilities = "abilities_json" if observed is None else "'[]' AS abilities_json"
    heroes_rows = conn.execute("SELECT id,external_id,class_name,name,role_summary,icon_url,threat_tags_json,"
                               + abilities + ",source,updated_at FROM heroes").fetchall()
    clause, params = "", ()
    if observed is not None:
        params = tuple(observed)
        clause = " WHERE item_type='upgrade' AND (counter_tags_json!='{}' OR class_name IN (" + ",".join("?" for _ in params) + "))"
    items_rows = conn.execute("SELECT id,external_id,class_name,name,item_type,slot_type,tier,cost,is_active,"
                              "description,icon_url,counter_tags_json,threat_tags_json,buy_timing,"
                              "'{}' AS properties_json,source,updated_at FROM items" + clause, params).fetchall()

    h_ext: dict[int, dict[str, Any]] = {}
    h_cls: dict[str, dict[str, Any]] = {}
    for row in heroes_rows:
        h = row_to_hero(row)
        if h["external_id"] is not None:
            h_ext[int(h["external_id"])] = h
        h_cls[h["class_name"]] = h

    i_ext: dict[int, dict[str, Any]] = {}
    i_cls: dict[str, dict[str, Any]] = {}
    for row in items_rows:
        it = row_to_item(row)
        if it["external_id"] is not None:
            i_ext[int(it["external_id"])] = it
        i_cls[it["class_name"]] = it

    return h_ext, h_cls, i_ext, i_cls


async def sync_assets_from_api(
    client: DeadlockAPIClient,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Fetch live heroes and items from assets.deadlock-api.com/v2 and upsert into SQLite.

    Preserves our curated verified threat_tags/counter_tags by matching normalized
    display names or class names, while updating live external IDs, patch costs,
    tiers, descriptions, properties, and icon URLs.
    """
    raw_heroes = await client.fetch_heroes()
    raw_items = await client.fetch_items()
    return await asyncio.to_thread(store_assets, raw_heroes, raw_items, db_path)


def store_assets(raw_heroes, raw_items, db_path, patch=None, status=None):
    now = utc_now_iso()

    # Build lookup tables from baseline rules so curated counter tags survive live syncs
    baseline_heroes_by_name = {_norm_key(h["name"]): h for h in BASELINE_HEROES}
    baseline_heroes_by_class = {h["class_name"]: h for h in BASELINE_HEROES}
    baseline_items_by_name = {_norm_key(i["name"]): i for i in BASELINE_ITEMS}
    baseline_items_by_class = {i["class_name"]: i for i in BASELINE_ITEMS}

    # Index hero abilities from items payload (type == "ability")
    # Real API v1 uses `heroes: [id, ...]`; also handle legacy `hero: int` cleanly.
    abilities_by_hero_id: dict[int, list[dict[str, Any]]] = {}
    for raw in raw_items:
        if raw.get("type") != "ability":
            continue
        ability_entry = {
            "external_id": raw.get("id"),
            "class_name": raw.get("class_name") or "",
            "name": raw.get("name") or raw.get("class_name") or "Ability",
            "description": _extract_description(raw.get("description")),
            "icon_url": _extract_icon_url(raw),
        }
        hero_ids = raw.get("heroes")
        if isinstance(hero_ids, list) and len(hero_ids) <= 4:
            for hid in hero_ids:
                if isinstance(hid, int):
                    abilities_by_hero_id.setdefault(hid, []).append(ability_entry)
        elif isinstance(raw.get("hero"), int):
            abilities_by_hero_id.setdefault(int(raw["hero"]), []).append(ability_entry)

    heroes_synced = 0
    items_synced = 0

    with get_db(db_path) as conn:
        if patch is not None:
            # Replace only the catalog in a single transaction. Drafts and history stay intact.
            conn.execute("DELETE FROM heroes WHERE source IN ('verified_baseline','deadlock_api_v1','deadlock_api_v2')")
            conn.execute("DELETE FROM items WHERE source IN ('verified_baseline','deadlock_api_v1','deadlock_api_v2')")
        for raw in raw_heroes:
            ext_id = raw.get("id")
            class_name = raw.get("class_name") or f"hero_{ext_id}"
            name = raw.get("name") or class_name
            if not isinstance(ext_id, int):
                continue
            # Skip non-selectable or disabled development stubs when flagged
            if raw.get("disabled") is True:
                continue
            if raw.get("player_selectable") is False:
                continue

            matched = baseline_heroes_by_class.get(class_name) or baseline_heroes_by_name.get(_norm_key(name))
            role_summary = matched["role_summary"] if matched else ""
            threat_tags = matched["threat_tags"] if matched else {}
            if isinstance(raw.get("description"), dict) and raw["description"].get("role"):
                role_summary = role_summary or str(raw["description"]["role"])

            abilities = abilities_by_hero_id.get(ext_id, [])
            icon_url = _extract_icon_url(raw)

            # Remove any placeholder row matching the same name/class without external_id
            if matched and matched["class_name"] != class_name:
                conn.execute(
                    "DELETE FROM heroes WHERE class_name = ? AND external_id IS NULL",
                    (matched["class_name"],),
                )

            conn.execute(
                """
                INSERT INTO heroes (
                    external_id, class_name, name, role_summary, icon_url,
                    threat_tags_json, abilities_json, source, raw_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'deadlock_api_v1', ?, ?)
                ON CONFLICT(class_name) DO UPDATE SET
                    external_id = excluded.external_id,
                    name = excluded.name,
                    role_summary = CASE WHEN excluded.role_summary != '' THEN excluded.role_summary ELSE heroes.role_summary END,
                    icon_url = excluded.icon_url,
                    threat_tags_json = CASE WHEN excluded.threat_tags_json != '{}' THEN excluded.threat_tags_json ELSE heroes.threat_tags_json END,
                    abilities_json = excluded.abilities_json,
                    source = 'deadlock_api_v1',
                    raw_json = excluded.raw_json,
                    updated_at = excluded.updated_at
                """,
                (
                    ext_id,
                    class_name,
                    name,
                    role_summary,
                    icon_url,
                    json.dumps(threat_tags),
                    json.dumps(abilities),
                    json.dumps(raw),
                    now,
                ),
            )
            heroes_synced += 1

        for raw in raw_items:
            ext_id = raw.get("id")
            if not isinstance(ext_id, int):
                continue
            item_type = str(raw.get("type") or "upgrade").lower()
            if item_type not in ("upgrade", "weapon", "ability"):
                continue
            # Skip retired/disabled duplicate upgrades so match & counter lookups stay clean
            if item_type == "upgrade" and (raw.get("disabled") is True or raw.get("shopable") is False):
                continue

            class_name = raw.get("class_name") or f"item_{ext_id}"
            name = raw.get("name") or class_name
            slot_type = _normalize_slot(raw.get("item_slot_type") or raw.get("shop_filters"))
            # Note: `raw_items` may contain renamed items (e.g. Curse -> Cursed Relic) matched by class_name
            cost_raw = raw.get("cost")
            tier = raw.get("item_tier")
            tier_int = int(tier) if isinstance(tier, (int, str)) and str(tier).isdigit() else None
            cost_int = int(cost_raw) if isinstance(cost_raw, int) else (TIER_COSTS.get(tier_int) if tier_int else None)

            activation = str(raw.get("activation") or "").lower()
            is_active = 1 if ("instant" in activation or "press" in activation or raw.get("is_active_item")) else 0

            desc = _extract_description(raw.get("description"))
            props = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
            icon_url = _extract_icon_url(raw)

            matched = baseline_items_by_class.get(class_name) or baseline_items_by_name.get(_norm_key(name))
            counter_tags = matched["counter_tags"] if matched else {}
            buy_timing = matched["buy_timing"] if matched else ""
            if matched and matched.get("threat_tags"):
                threat_tags = matched["threat_tags"]
            else:
                threat_tags = _infer_threat_tags_from_properties(item_type, desc, props)

            if matched and matched["class_name"] != class_name:
                conn.execute(
                    "DELETE FROM items WHERE class_name = ? AND external_id IS NULL",
                    (matched["class_name"],),
                )

            conn.execute(
                """
                INSERT INTO items (
                    external_id, class_name, name, item_type, slot_type, tier, cost, is_active,
                    description, icon_url, counter_tags_json, threat_tags_json, buy_timing,
                    properties_json, source, raw_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'deadlock_api_v1', ?, ?)
                ON CONFLICT(class_name) DO UPDATE SET
                    external_id = excluded.external_id,
                    name = excluded.name,
                    item_type = excluded.item_type,
                    slot_type = excluded.slot_type,
                    tier = excluded.tier,
                    cost = excluded.cost,
                    is_active = excluded.is_active,
                    description = CASE WHEN excluded.description != '' THEN excluded.description ELSE items.description END,
                    icon_url = excluded.icon_url,
                    counter_tags_json = CASE WHEN excluded.counter_tags_json != '{}' THEN excluded.counter_tags_json ELSE items.counter_tags_json END,
                    threat_tags_json = CASE WHEN excluded.threat_tags_json != '{}' THEN excluded.threat_tags_json ELSE items.threat_tags_json END,
                    buy_timing = CASE WHEN excluded.buy_timing != '' THEN excluded.buy_timing ELSE items.buy_timing END,
                    properties_json = excluded.properties_json,
                    source = 'deadlock_api_v1',
                    raw_json = excluded.raw_json,
                    updated_at = excluded.updated_at
                """,
                (
                    ext_id,
                    class_name,
                    name,
                    item_type,
                    slot_type,
                    tier_int,
                    cost_int,
                    is_active,
                    desc or (matched["description"] if matched else ""),
                    icon_url,
                    json.dumps(counter_tags),
                    json.dumps(threat_tags),
                    buy_timing,
                    json.dumps(props),
                    json.dumps(raw),
                    now,
                ),
            )
            items_synced += 1

        # Remove any stale offline baseline placeholders left behind by item/hero renames
        if heroes_synced > 0:
            conn.execute("DELETE FROM heroes WHERE source = 'verified_baseline' AND external_id IS NULL")
        if items_synced > 0:
            conn.execute("DELETE FROM items WHERE source = 'verified_baseline' AND external_id IS NULL")

        set_meta(conn, "data_source", "deadlock_api_v1")
        set_meta(conn, "last_sync_at", now)
        if patch is not None:
            set_meta(conn, "patch_catalog", "1")
            set_meta(conn, "guide_patch", json.dumps(patch))
            set_meta(conn, "patch_status", json.dumps(status))

    return {
        "heroes_synced": heroes_synced,
        "items_synced": items_synced,
        "synced_at": now,
        "source": "deadlock_api_v1",
    }
