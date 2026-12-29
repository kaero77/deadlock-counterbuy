"""Deadlock patch detection and offline guide updates. No game process access."""
import hashlib
import json
import re
from time import time

from .config import APP_VERSION, FRONTEND_DIR
from .database import SEASONAL_NAMES, get_db, get_meta, set_meta
from .match_log import game_log
from .deadlock_client import CatalogRows


def steam_manifest():
    log = game_log()
    return log.parents[4] / "appmanifest_1422450.acf" if log else None


def installed_build(path=None):
    try:
        path = path or steam_manifest()
        if path:
            text = path.read_text("utf8", errors="ignore")
            found = re.search(r'(?im)^\s*"buildid"\s+"([1-9]\d{0,18})"', text)
            if found:
                return found[1]
    except OSError:
        pass
    return None


def due(build, state, now=None):
    """Check at most daily per build, with a cooldown after a failed request."""
    now = time() if now is None else now
    if not build:
        return False
    if (state.get("failed") and state.get("attempt_build") == build
            and 0 <= now - state.get("attempt", 0) < state.get("backoff", 1800)):
        return False
    return (state.get("synced_build") != build or state.get("version") != APP_VERSION
            or not 0 <= now - state.get("success", 0) < 86400)


def read_status(db_path):
    with get_db(db_path) as conn:
        return json.loads(get_meta(conn, "patch_status", "{}"))


def save_attempt(db_path, state):
    with get_db(db_path) as conn:
        set_meta(conn, "patch_status", json.dumps(state))


def fingerprint(row):
    fields = ("class_name", "name", "description", "type", "properties", "cost",
              "item_tier", "heroes", "shopable", "disabled", "item_slot_type", "image_webp",
              "shop_image_webp", "is_active_item", "upgrades")
    data = json.dumps([row.get(k) for k in fields], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def validate(heroes, items):
    if not isinstance(heroes, list) or not isinstance(items, (list, CatalogRows)):
        raise ValueError("Invalid asset records")
    abilities = {}
    shop_count = item_count = 0
    for rows in (heroes, items):
        ids, codes = set(), set()
        for x in rows:
            if not (isinstance(x, dict) and type(x.get("id")) is int and x["id"] >= 0
                    and isinstance(x.get("class_name"), str) and x["class_name"]
                    and isinstance(x.get("name"), str)):
                raise ValueError("Invalid asset records")
            if x["id"] in ids or x["class_name"] in codes:
                raise ValueError("Duplicate assets")
            ids.add(x["id"])
            codes.add(x["class_name"])
            if rows is items:
                item_count += 1
                if x.get("type") == "ability":
                    abilities[x["class_name"]] = x["id"]
                if (x.get("type") == "upgrade" and x.get("shopable")
                        and not x.get("disabled") and x["class_name"] not in SEASONAL_NAMES):
                    if type(x.get("cost")) is not int or not 0 < x["cost"] <= 100000:
                        raise ValueError("Invalid purchase costs")
                    shop_count += 1
    playable = [h for h in heroes if h.get("player_selectable") and not h.get("disabled")]
    if len(playable) < 42 or shop_count < 160 or len(abilities) < 350 or item_count < 780:
        raise ValueError("Incomplete asset catalog")
    for hero in playable:
        slots = [hero.get("items", {}).get(f"signature{j}") for j in range(1, 5)]
        if len(set(slots)) != 4 or not set(slots) <= abilities.keys():
            raise ValueError("Incomplete hero kit")
    return playable, abilities


def guide_patch(heroes, items):
    from .sync_service import _extract_description

    playable, abilities = validate(heroes, items)
    root = FRONTEND_DIR / "abilities"
    base = json.loads((root / "fingerprints.json").read_text("utf8"))
    roster = json.loads((root / "matchups.json").read_text("utf8"))
    changed = {}
    missing = set(base)
    for row in items:
        key = str(row["id"])
        missing.discard(key)
        if base.get(key) == fingerprint(row):
            continue
        kind = row["type"]
        if kind not in ("upgrade", "weapon", "ability"):
            raise ValueError("Unknown catalog type")
        entry = dict(code=row["class_name"], name=row["name"] or row["class_name"], group=kind,
                     effect=_extract_description(row.get("description")))
        if kind == "upgrade":
            entry["group"] = "inactive"
            if row.get("shopable") and not row.get("disabled"):
                entry.update(group="special", cost=row["cost"])
            entry["stats"] = {k: v["value"] for k, v in (row.get("properties") or {}).items()
                              if v.get("value") not in (None, "0", "", "0.0", "0m")
                              and not k.startswith("Ability") and k != "ChannelMoveSpeed"}
        if row.get("heroes"):
            entry["heroes"] = [int(h) for h in row["heroes"]]
        changed[key] = entry
    current = {str(h["id"]): dict(name=h["name"], kit=[
        abilities[h["items"][f"signature{j}"]] for j in range(1, 5)]) for h in playable}
    affected = [k for k, h in current.items() if h["kit"] != roster.get(k, {}).get("kit")
                or any(str(a) in changed for a in h["kit"])]
    return dict(records=changed, removed=sorted(missing), heroes=current, affected=affected,
                version=APP_VERSION, retired=sorted(roster.keys() - current.keys()))
