"""Event-driven live-demo SSE client for the public Deadlock API."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .config import CORE_API_BASE, DEADLOCK_API_KEY, HTTP_TIMEOUT_SECONDS, USER_AGENT

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class LiveTrackingError(RuntimeError):
    pass


def _headers() -> dict[str, str]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if DEADLOCK_API_KEY:
        headers["X-API-Key"] = DEADLOCK_API_KEY
    return headers


def _flat_row(row: dict[str, Any]) -> dict[str, Any]:
    flat: dict[str, Any] = {}

    def visit(value: Any, prefix: str = "") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{prefix}.{key}" if prefix else str(key))
            return
        normalized = re.sub(r"[^a-z0-9]", "", prefix.casefold())
        flat[normalized] = value

    visit(row)
    return flat


def _pick(flat: dict[str, Any], *names: str) -> Any:
    for name in names:
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        if key in flat and flat[key] is not None:
            return flat[key]
    return None


def normalize_player_row(
    row: dict[str, Any],
    heroes_by_external_id: dict[int, dict[str, Any]],
    local_account_id: int | None,
) -> tuple[str | None, int | None, dict[str, Any]]:
    """Map known schema aliases while leaving unavailable metrics unknown."""
    flat = _flat_row(row)

    def number(*aliases: str) -> int | None:
        value = _pick(flat, *aliases)
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    raw_account = number("account_id", "steam_id", "m_steamID", "m_unEconAccountID")
    account_id = raw_account
    if raw_account is not None and raw_account > 10_000_000_000_000_000:
        account_id = raw_account - 76_561_197_960_265_728
    hero_id = number("hero_id", "m_nHeroID", "m_PlayerDataGlobal.m_nHeroID")
    hero = heroes_by_external_id.get(hero_id) if hero_id is not None else None
    team = number("team", "m_iTeamNum", "m_iTeam", "team_num")
    if team in (2, 3):
        team -= 2
    name = _pick(flat, "player_name", "steam_name", "m_iszPlayerName", "m_szPlayerName", "m_sFriendName")
    patch = {
        "player_name": str(name) if name else (hero or {}).get("name", "Unknown player"),
        "team": team,
        "team_name": "Amber Hand" if team == 0 else "Sapphire Flame" if team == 1 else "Unknown team",
        "hero_id": hero_id,
        "hero_class_name": (hero or {}).get("class_name"),
        "hero_name": (hero or {}).get("name", f"Hero #{hero_id}" if hero_id is not None else "Unknown hero"),
        "hero_icon_url": (hero or {}).get("icon_url", ""),
        "hero_threat_tags": (hero or {}).get("threat_tags", {}),
        "kills": number("kills", "m_iKills", "m_nKills", "m_PlayerDataGlobal.m_iKills", "m_PlayerDataGlobal.m_nKills"),
        "deaths": number("deaths", "m_iDeaths", "m_nDeaths", "m_PlayerDataGlobal.m_iDeaths", "m_PlayerDataGlobal.m_nDeaths"),
        "assists": number("assists", "m_iAssists", "m_nAssists", "m_PlayerDataGlobal.m_iAssists", "m_PlayerDataGlobal.m_nAssists"),
        "souls": number("souls", "net_worth", "m_nNetWorth", "m_iNetWorth", "m_PlayerDataGlobal.m_nNetWorth", "m_PlayerDataGlobal.m_iNetWorth", "m_nCurrency"),
        "hero_damage": number("hero_damage", "m_nHeroDamage", "m_iHeroDamage", "m_PlayerDataGlobal.m_nHeroDamage"),
        "hero_healing": number("hero_healing", "healing", "m_nHealing", "m_iHealing", "m_PlayerDataGlobal.m_nHealing"),
        "health": number("health", "m_iHealth"),
        "max_health": number("max_health", "m_iMaxHealth"),
        "level": number("level", "m_nLevel", "m_iLevel"),
        "ultimate_ready": _pick(flat, "ultimate_ready"),
        "ultimate_trained": _pick(flat, "ultimate_trained"),
        "entity_index": number("entity_index", "__entity_index", "m_nEntityIndex"),
        "controller_entity_index": number("controller_entity_index", "m_hController", "m_hPlayerController"),
    }
    if not name:
        patch.pop("player_name")
    if team not in (0, 1):
        patch.pop("team")
        patch.pop("team_name")
        team = None
    if hero_id is None:
        for key in ("hero_class_name", "hero_name", "hero_icon_url", "hero_threat_tags"):
            patch.pop(key)
    slot = number("player_slot", "m_nPlayerSlot", "m_iPlayerSlot", "m_unLobbyPlayerSlot")
    if slot is not None:
        patch["player_slot"] = slot
    patch["account_id"] = account_id
    patch["is_local"] = account_id == local_account_id if account_id is not None and local_account_id is not None else False
    identity = str(account_id) if account_id is not None else (str(patch["entity_index"]) if patch["entity_index"] is not None else None)
    return identity, team, {key: value for key, value in patch.items() if value is not None}


async def live_player_tables(match_id: int) -> list[str]:
    """Read the live match schema once, then select only player entity tables."""
    url = f"{CORE_API_BASE}/matches/demo/schema"
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, headers=_headers()) as client:
            response = await client.get(url, params={"match_id": match_id})
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise LiveTrackingError(f"Could not read live match schema: {exc}") from exc

    tables = payload.get("tables", []) if isinstance(payload, dict) else []
    names = [str(table.get("name", "")) for table in tables if isinstance(table, dict)]
    selected = [name for name in names if name in {"CCitadelPlayerController", "CCitadelPlayerPawn"}]
    if not selected:
        raise LiveTrackingError("This match schema did not expose player controller or pawn tables.")
    return selected


async def stream_live_table(match_id: int, table: str) -> AsyncIterator[dict[str, Any]]:
    """Yield changed entity rows from one live table; the HTTP stream is event-driven."""
    if not _IDENTIFIER.fullmatch(table):
        raise LiveTrackingError("Invalid live table name.")
    url = f"{CORE_API_BASE}/matches/demo/live/query"
    timeout = httpx.Timeout(connect=12.0, read=None, write=12.0, pool=12.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, headers={**_headers(), "Accept": "text/event-stream"}) as client:
            async with client.stream(
                "GET",
                url,
                params={"match_id": match_id, "query": f"SELECT * FROM {table}"},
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
    except httpx.HTTPError as exc:
        raise LiveTrackingError(f"Live stream disconnected: {exc}") from exc
