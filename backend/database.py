"""SQLite persistence layer for Deadlock Counterbuy.

Stores synced/baseline heroes, items, verified counter rules, cached matches,
and user-saved enemy drafts/loadouts in a single local SQLite file.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH, FRONTEND_DIR

# Archive the event by exact code so normal winter-themed items remain available.
SEASONAL_NAMES = {
    code: name for code, name, *_ in json.loads(
        (FRONTEND_DIR / "event-templates.json").read_text(encoding="utf-8")
    )
}
SHOP_WHERE = "item_type = 'upgrade' AND class_name NOT IN (" + ",".join("?" for _ in SEASONAL_NAMES) + ")"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS match_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    saved_at TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS heroes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id INTEGER UNIQUE,
    class_name TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    role_summary TEXT DEFAULT '',
    icon_url TEXT DEFAULT '',
    threat_tags_json TEXT NOT NULL DEFAULT '{}',
    abilities_json TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT 'verified_baseline',
    raw_json TEXT DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id INTEGER UNIQUE,
    class_name TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    item_type TEXT NOT NULL DEFAULT 'upgrade',
    slot_type TEXT NOT NULL DEFAULT 'vitality',
    tier INTEGER,
    cost INTEGER,
    is_active INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    icon_url TEXT DEFAULT '',
    counter_tags_json TEXT NOT NULL DEFAULT '{}',
    threat_tags_json TEXT NOT NULL DEFAULT '{}',
    buy_timing TEXT DEFAULT '',
    properties_json TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT 'verified_baseline',
    raw_json TEXT DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matches (
    match_id INTEGER PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    source TEXT NOT NULL,
    duration_s INTEGER,
    winning_team INTEGER,
    start_time INTEGER,
    raw_metadata_json TEXT NOT NULL,
    parsed_summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    enemy_heroes_json TEXT NOT NULL DEFAULT '[]',
    enemy_items_json TEXT NOT NULL DEFAULT '[]',
    ally_hero TEXT DEFAULT '',
    build_focus TEXT NOT NULL DEFAULT 'balanced',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_heroes_name ON heroes(name);
CREATE INDEX IF NOT EXISTS idx_items_name ON items(name);
CREATE INDEX IF NOT EXISTS idx_items_slot ON items(slot_type);
CREATE INDEX IF NOT EXISTS idx_items_type ON items(item_type);
-- Count counters without touching large raw catalog rows on each health check.
CREATE INDEX IF NOT EXISTS idx_counter_upgrades ON items(item_type)
    WHERE item_type = 'upgrade' AND counter_tags_json != '{}';
"""


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def get_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with get_db(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO meta (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (key, value, now),
    )


def row_to_hero(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "external_id": row["external_id"],
        "class_name": row["class_name"],
        "name": row["name"],
        "role_summary": row["role_summary"],
        "icon_url": row["icon_url"],
        "threat_tags": json.loads(row["threat_tags_json"] or "{}"),
        "abilities": json.loads(row["abilities_json"] or "[]"),
        "source": row["source"],
        "updated_at": row["updated_at"],
    }


def row_to_item(row: sqlite3.Row) -> dict[str, Any]:
    name = row["name"]
    if not name or name.startswith("upgrade_"):
        code = row["class_name"]
        name = SEASONAL_NAMES.get(code) or code.removeprefix("upgrade_").replace("_", " ").title()
    return {
        "id": row["id"],
        "external_id": row["external_id"],
        "class_name": row["class_name"],
        "name": name,
        "item_type": row["item_type"],
        "slot_type": row["slot_type"],
        "tier": row["tier"],
        "cost": row["cost"],
        "is_active": bool(row["is_active"]),
        "description": row["description"],
        "icon_url": row["icon_url"],
        "counter_tags": json.loads(row["counter_tags_json"] or "{}"),
        "threat_tags": json.loads(row["threat_tags_json"] or "{}"),
        "buy_timing": row["buy_timing"],
        "properties": json.loads(row["properties_json"] or "{}"),
        "source": row["source"],
        "updated_at": row["updated_at"],
    }
