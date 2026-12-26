"""Event-driven live-demo SSE client for the public Deadlock API."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .config import CORE_API_BASE, DEADLOCK_API_KEY, HTTP_TIMEOUT_SECONDS, USER_AGENT




class LiveTrackingError(RuntimeError):
    pass


def _headers() -> dict[str, str]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if DEADLOCK_API_KEY:
        headers["X-API-Key"] = DEADLOCK_API_KEY
    return headers



# Controller snapshots include both player and inventory data. Project only the
# fields we display or score, excluding high-frequency movement and pawn data.
FIELDS = "m_nHeroID m_iGoldNetWorth m_iGold m_iPlayerKills m_iDeaths m_iPlayerAssists m_iHeroDamage m_iHeroHealing m_iLevel m_iHealth m_iHealthMax m_bUltimateTrained m_flUltimateCooldownStart m_flUltimateCooldownEnd m_flUltimateStoppedCooldownRemaining m_vecUpgrades".split()
COLUMNS = ["tick", "entity_index", "m_iTeamNum", "m_unEconAccountID", "m_iszPlayerName"]
COLUMNS.extend("m_PlayerDataGlobal__" + field for field in FIELDS)
QUERY = "SELECT " + ", ".join(f'"{field}"' for field in COLUMNS) + " FROM CCitadelPlayerController"


def fill_live_ids(heroes, hero_classes, items, item_classes):
    """Prefer synced records. Resolve offline IDs from the public asset index."""
    from pathlib import Path

    index = json.loads(Path(__file__).with_name("live_ids.json").read_text(encoding="utf8"))
    for kind, lookup, catalog in (("heroes", heroes, hero_classes), ("items", items, item_classes)):
        names = {item["name"].casefold(): item for item in catalog.values()}
        for key, (code, name) in index[kind].items():
            record = catalog.get(code) or names.get(name.casefold())
            lookup.setdefault(int(key), record or {"name": name, "class_name": code})


def inventory(values, items):
    result = []
    for raw in values:
        if isinstance(raw, str) and re.fullmatch("[0-9a-fA-F]{16}", raw):
            raw = int.from_bytes(bytes.fromhex(raw), "little")
        if not isinstance(raw, int) or not raw:
            continue
        item = items.get(raw, {})
        result.append({"class_name": item.get("class_name", str(raw)),
                       "name": item.get("name", f"Upgrade #{raw}"),
                       "threat_tags": item.get("threat_tags", {})})
    return result


def player_patch(row, heroes, items):
    team = row.get("m_iTeamNum")
    if team is not None and team not in (2, 3):
        return {}
    data = {k.removeprefix("m_PlayerDataGlobal__"): v for k, v in row.items() if v is not None}
    fields = {"m_iPlayerKills": "kills", "m_iPlayerAssists": "assists", "m_iDeaths": "deaths",
              "m_iGoldNetWorth": "souls", "m_iGold": "wallet", "m_iHeroDamage": "hero_damage",
              "m_iHeroHealing": "hero_healing", "m_iHealth": "health", "m_iHealthMax": "max_health",
              "m_iLevel": "level", "m_bUltimateTrained": "ultimate_trained",
              "m_iszPlayerName": "player_name"}
    patch = {alias: data[key] for key, alias in fields.items() if key in data}
    if team:
        patch.update(team=team - 2, team_name="Amber Hand" if team == 2 else "Sapphire Flame")
    hero_id = data.get("m_nHeroID")
    if hero_id:
        hero = heroes.get(hero_id, {})
        patch.update(hero_id=hero_id, hero_name=hero.get("name", f"Hero #{hero_id}"),
                     hero_class_name=hero.get("class_name"), hero_threat_tags=hero.get("threat_tags", {}))
    if isinstance(data.get("m_vecUpgrades"), list):
        patch["active_items"] = inventory(data["m_vecUpgrades"], items)
    return patch


async def stream_live_table(match_id: int) -> AsyncIterator[dict[str, Any]]:
    """Read one live stream without requesting a completed replay first."""
    url = f"{CORE_API_BASE}/matches/demo/live/query"
    timeout = httpx.Timeout(connect=12.0, read=90.0, write=12.0, pool=12.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, headers={**_headers(), "Accept": "text/event-stream"}) as client:
            async with client.stream(
                "GET",
                url,
                params={"match_id": match_id, "query": QUERY},
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", errors="replace")[:500]
                    raise LiveTrackingError(f"Live stream returned HTTP {response.status_code}: {body}")
                event_name = "message"
                data_lines: list[str] = []
                async for line in response.aiter_lines():
                    if not line:
                        if data_lines:
                            raw_data = "\n".join(data_lines)
                            data_lines.clear()
                            if event_name == "error":
                                raise LiveTrackingError(raw_data[:500])
                            if event_name == "end":
                                return
                            if event_name == "status":
                                yield {"relay_status": raw_data[:300]}
                            if event_name == "message":
                                try:
                                    row = json.loads(raw_data)
                                except ValueError:
                                    row = None
                                if isinstance(row, dict):
                                    yield row
                        event_name = "message"
                    elif line.startswith("event:"):
                        event_name = line[6:].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                raise LiveTrackingError("Broadcast disconnected. Choose Track Match to reconnect.")
    except httpx.HTTPError as exc:
        raise LiveTrackingError(f"Live stream disconnected: {exc}") from exc
