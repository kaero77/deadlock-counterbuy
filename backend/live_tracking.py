"""Event-driven live-demo SSE client for the public Deadlock API."""

from __future__ import annotations

import json
from email.utils import parsedate_to_datetime
from math import ceil
from time import time
import re
from functools import lru_cache
from pathlib import Path
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .config import CORE_API_BASE, DEADLOCK_API_KEY, USER_AGENT



class LiveTrackingError(RuntimeError):
    pass


class RelayUnavailable(LiveTrackingError):
    """The spectator request succeeded but the game never published a stream."""


class LiveRateLimit(LiveTrackingError):
    """Respect Retry-After, with a local minimum pause when no reset is supplied."""

    def __init__(self, retry_after=None):
        try:
            seconds = int(retry_after)
        except (TypeError, ValueError):
            try:
                seconds = ceil(parsedate_to_datetime(str(retry_after)).timestamp() - time())
            except (ValueError, TypeError, OverflowError, OSError):
                seconds = 0
        self.seconds = seconds if seconds > 0 else 60
        message = (f"Wait at least {seconds}s." if seconds > 0 else
                   "No reset time supplied. Counterbuy pauses requests for 60s. The limit may last longer.")
        super().__init__("Live API rate limit (429). " + message)


def stream_error(body, status=None, retry_after=None):
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        status = status or payload.get("status")
        body = str(payload.get("error") or payload.get("message") or body)
    message = body.lower()
    if "relay never started" in message or "broadcast has not started yet" in message:
        return RelayUnavailable(
            "Valve's relay did not start the broadcast. A spectator can appear without sending any data. "
            "Repeated requests may return the same feed.")
    if str(status) == "429":
        return LiveRateLimit(retry_after)
    if status:
        return LiveTrackingError(f"Broadcast unavailable (HTTP {status}). Try again later or use Live Draft.")
    return LiveTrackingError(body[:300] if payload is None else "Broadcast unavailable. Try Live Draft.")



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


@lru_cache(maxsize=1)
def asset_index():
    return json.loads(Path(__file__).with_name("live_ids.json").read_text(encoding="utf8"))


def fill_live_ids(heroes, hero_classes, items, item_classes):
    """Resolve historical and live IDs even before the first asset sync."""
    index = asset_index()
    names = {h["name"].casefold(): h for h in hero_classes.values()}
    for key, (code, name) in index["heroes"].items():
        hero = heroes.get(int(key)) or hero_classes.get(code) or names.get(name.casefold())
        record = dict(hero or {"class_name": code, "name": name}, external_id=int(key))
        heroes[int(key)] = record
        if hero:
            hero_classes[hero["class_name"]] = record
    names = {i["name"].casefold(): i for i in item_classes.values()}
    for key, (code, name, kind, slot, cost, components) in index["items"].items():
        known = items.get(int(key)) or item_classes.get(code) or names.get(name.casefold())
        record = dict(known or {"name": name, "class_name": code, "slot_type": slot or "unknown", "cost": cost},
                      external_id=int(key), item_type=kind)
        if record["name"].startswith(("upgrade_", "ability_")):
            record["name"] = name
        items[int(key)] = record


def inventory(values, items):
    result = []
    for raw in values:
        if isinstance(raw, str) and re.fullmatch("[0-9a-fA-F]{16}", raw):
            raw = int.from_bytes(bytes.fromhex(raw), "little")
        if not isinstance(raw, int) or not raw:
            continue
        item = items.get(raw, {})
        if item.get("item_type") == "ability":
            continue
        result.append({"cost": item.get("cost"), "class_name": item.get("class_name", str(raw)),
                       "name": item.get("name", "Unlisted upgrade"),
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
        patch.update(hero_id=hero_id, hero_name=hero.get("name", "Unlisted hero"),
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
                    raise stream_error(body, response.status_code, response.headers.get("Retry-After"))
                event_name = "message"
                data_lines: list[str] = []
                async for line in response.aiter_lines():
                    if not line:
                        if data_lines:
                            raw_data = "\n".join(data_lines)
                            data_lines.clear()
                            if event_name == "error":
                                raise stream_error(raw_data)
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
