"""Deterministic match parser and counter-item recommendation engine.

Zero hallucinations: every recommended item comes strictly from SQLite `items`,
and every score contribution traces back to verified hero threat tags or active
enemy items parsed from match metadata / manual draft input.
"""

from __future__ import annotations

from typing import Any

from .config import THREAT_LABELS
from .database import SEASONAL_NAMES
from .explainer import ExplanationProvider, GroundedTemplateExplainer


# Verified flag convention in deadlock-api match metadata:
# Items with `sold_time_s` > 0 are no longer active in the player's inventory.
# When flags indicate an item was consumed as an upgrade component, it is also
# replaced by its higher-tier upgrade.
def extract_active_player_items(raw_items: list[dict[str, Any]] | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split a player's item history into (active_items, sold_or_upgraded_items)."""
    active: list[dict[str, Any]] = []
    inactive: list[dict[str, Any]] = []
    for entry in raw_items or []:
        sold_time = entry.get("sold_time_s")
        # Treat missing/0/negative sold_time_s as still held
        is_sold = isinstance(sold_time, (int, float)) and sold_time > 0
        if is_sold:
            inactive.append(entry)
        else:
            active.append(entry)
    return active, inactive


def _infer_phase_bucket(tier: int | None, cost: int | None) -> str:
    if cost is not None:
        if cost <= 1600:
            return "early"
        if cost <= 3200:
            return "mid"
        return "late"
    if tier is not None:
        if tier <= 1:
            return "early"
        if tier <= 2:
            return "mid"
        return "late"
    return "situational"


def _normalize_team(raw_team: Any) -> int:
    if isinstance(raw_team, int):
        return raw_team
    if isinstance(raw_team, str):
        lower = raw_team.lower()
        if "sapphire" in lower or "1" in lower:
            return 1
        return 0
    return 0


def parse_match_metadata(
    raw_metadata: dict[str, Any],
    heroes_by_external_id: dict[int, dict[str, Any]],
    heroes_by_class: dict[str, dict[str, Any]],
    items_by_external_id: dict[int, dict[str, Any]],
    items_by_class: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Normalize a deadlock-api `/v1/matches/{id}/metadata` payload.

    Handles both real Valve/deadlock-api schema (`match_info.players[]` with
    `upgrade_id` / `sold_time_s`) and cleanly annotates any unknown IDs if the
    local asset cache has not been synced yet.
    """
    info = raw_metadata.get("match_info") if isinstance(raw_metadata.get("match_info"), dict) else raw_metadata
    raw_players = info.get("players") or []

    players: list[dict[str, Any]] = []
    for idx, p in enumerate(raw_players):
        hero_ext_id = p.get("hero_id")
        hero_class = p.get("hero_class_name") or ""
        hero = None
        if isinstance(hero_ext_id, int):
            hero = heroes_by_external_id.get(hero_ext_id)
        if not hero and hero_class:
            hero = heroes_by_class.get(hero_class)

        active_raw, inactive_raw = extract_active_player_items(p.get("items"))

        active_items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        abilities = {}
        unknown_count = 0
        unknown = set()
        for entry in active_raw:
            raw_item_id = entry.get("item_id")
            raw_upgrade_id = entry.get("upgrade_id")
            # In real deadlock-api match metadata, `item_id` is the purchased item/ability
            # while `upgrade_id` is 0 for normal items (or the specific ability-upgrade ID).
            item_ext_id = raw_item_id if isinstance(raw_item_id, int) and raw_item_id > 0 else (
                raw_upgrade_id if isinstance(raw_upgrade_id, int) and raw_upgrade_id > 0 else None
            )
            item_class = entry.get("class_name") or ""
            item = None
            if isinstance(item_ext_id, int):
                item = items_by_external_id.get(item_ext_id)
            if not item and item_class:
                item = items_by_class.get(item_class)

            if item:
                # Exclude hero abilities from the shop-item build list
                if item.get("item_type") == "ability":
                    abilities[item["class_name"]] = item["name"]
                    continue
                if item.get("item_type") != "upgrade":
                    continue
                dedupe_key = item["class_name"]
                if dedupe_key in seen_ids:
                    continue
                seen_ids.add(dedupe_key)
                active_items.append(
                    {
                        "class_name": item["class_name"],
                        "external_id": item.get("external_id"),
                        "name": item["name"],
                        "slot_type": item["slot_type"],
                        "tier": item.get("tier"),
                        "cost": item.get("cost"),
                        "icon_url": item.get("icon_url") or "",
                        "threat_tags": item.get("threat_tags") or {},
                    }
                )
            elif item_ext_id is not None:
                if item_ext_id not in unknown:
                    unknown.add(item_ext_id)
                    unknown_count += 1

        # Fallback: extract latest damage/healing from `stats` timeline when present
        last_stat = p["stats"][-1] if isinstance(p.get("stats"), list) and p["stats"] else {}
        hero_damage = p.get("player_damage", p.get("hero_damage", last_stat.get("player_damage", 0)))
        hero_healing = p.get("hero_healing", last_stat.get("player_healing", last_stat.get("hero_healing", 0)))

        team = _normalize_team(p.get("team", idx >= 6))
        net_worth = p.get("net_worth")
        if net_worth is None:
            net_worth = p.get("souls", last_stat.get("net_worth"))

        players.append(
            {
                "account_id": p.get("account_id"),
                "player_slot": p.get("player_slot", idx),
                "player_name": p.get("player_name") or p.get("name") or "",
                "team": team,
                "hero_id": hero_ext_id or (hero or {}).get("external_id"),
                "hero_class_name": hero["class_name"] if hero else (hero_class or f"unknown_hero_{hero_ext_id}"),
                "hero_name": hero["name"] if hero else "Unlisted hero",
                "hero_icon_url": hero.get("icon_url", "") if hero else "",
                "hero_role_summary": hero.get("role_summary", "") if hero else "",
                "hero_threat_tags": hero.get("threat_tags", {}) if hero else {},
                "kills": int(p.get("kills", 0) or 0),
                "deaths": int(p.get("deaths", 0) or 0),
                "assists": int(p.get("assists", 0) or 0),
                "net_worth": int(net_worth or 0),
                "hero_damage": int(hero_damage or 0),
                "hero_healing": int(hero_healing or 0),
                "abilities": list(abilities.values()),
                "unknown_count": unknown_count,
                "active_items": active_items,
                "sold_items_count": len(inactive_raw),
            }
        )

    team_0 = [p for p in players if p["team"] == 0]
    team_1 = [p for p in players if p["team"] == 1]

    return {
        "match_id": info.get("match_id") or raw_metadata.get("match_id"),
        "duration_s": info.get("duration_s"),
        "winning_team": info.get("winning_team"),
        "start_time": info.get("start_time"),
        "teams": {
            "0": {"name": "Hidden King", "players": team_0},
            "1": {"name": "Archmother", "players": team_1},
        },
        "players_count": len(players),
    }


def build_threat_profile(enemy_players: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Aggregate enemy hero kits, stats, and active items into scored threat vectors."""
    totals: dict[str, float] = {k: 0.0 for k in THREAT_LABELS}
    source_weights: dict[str, dict[str, float]] = {k: {} for k in THREAT_LABELS}
    hero_weights: dict[str, dict[str, float]] = {k: {} for k in THREAT_LABELS}

    def add_signal(tag: str, weight: float, reason: str, hero_name: str | None = None) -> None:
        if tag not in totals or weight <= 0:
            return
        totals[tag] += weight
        if reason:
            source_weights[tag][reason] = source_weights[tag].get(reason, 0.0) + weight
        if hero_name:
            hero_weights[tag][hero_name] = hero_weights[tag].get(hero_name, 0.0) + weight

    for player in enemy_players:
        hero_name = player.get("hero_name") or "Enemy"
        # 1. Hero kit threat tags
        hero_tags = player.get("hero_threat_tags") or {}
        for tag, weight in hero_tags.items():
            add_signal(tag, float(weight), f"{hero_name} kit", hero_name)

        # 2. Active enemy items (sold/consumed items already excluded)
        for item in player.get("active_items") or []:
            item_tags = item.get("threat_tags") or {}
            item_name = item.get("name") or "Item"
            for tag, weight in item_tags.items():
                add_signal(tag, float(weight), f"{hero_name} ({item_name})", hero_name)

        pair = player.get("combination")
        if pair:
            source = " + ".join(pair["items"])
            add_signal(pair["tag"], .5, f"{hero_name} ({source})", hero_name)

        # 3. Live/match performance amplification when stats are present
        if (player.get("hero_healing") or 0) >= 8000:
            add_signal("healing_sustain", 1.2, f"{hero_name} high healing", hero_name)
        if (player.get("kills") or 0) >= 8 and (player.get("hero_threat_tags") or {}).get("bullet_dps", 0) >= 1.5:
            add_signal("bullet_dps", 0.8, f"Fed {hero_name}", hero_name)
        if (player.get("kills") or 0) >= 8 and (player.get("hero_threat_tags") or {}).get("spirit_burst", 0) >= 1.5:
            add_signal("spirit_burst", 0.8, f"Fed {hero_name}", hero_name)

    max_score = max(totals.values(), default=0.0)
    profile: dict[str, dict[str, Any]] = {}
    for key, meta in THREAT_LABELS.items():
        score = round(totals[key], 2)
        normalized = int(round((score / max_score) * 100)) if max_score > 0 else 0
        severity = (
            "critical" if score >= 5.0
            else "high" if score >= 3.0
            else "medium" if score >= 1.5
            else "low" if score > 0
            else "none"
        )
        ranked_sources = [k for k, _ in sorted(source_weights[key].items(), key=lambda kv: kv[1], reverse=True)]
        ranked_heroes = [k for k, _ in sorted(hero_weights[key].items(), key=lambda kv: kv[1], reverse=True)]
        profile[key] = {
            "key": key,
            "label": meta["label"],
            "short": meta["short"],
            "description": meta["description"],
            "score": score,
            "percent": normalized,
            "severity": severity,
            "sources": ranked_sources,
            "heroes": ranked_heroes,
        }
    return profile


def recommend_counter_items(
    enemy_players: list[dict[str, Any]],
    catalog_items: list[dict[str, Any]],
    build_focus: str = "balanced",
    max_cost: int | None = None,
    limit: int = 8,
    explainer: ExplanationProvider | None = None,
) -> dict[str, Any]:
    """Compute ranked counter-item recommendations from verified SQLite items."""
    explainer = explainer or GroundedTemplateExplainer()
    focus = (build_focus or "balanced").lower()
    if focus not in ("balanced", "weapon", "vitality", "spirit"):
        focus = "balanced"

    threat_profile = build_threat_profile(enemy_players)
    candidates: list[dict[str, Any]] = []

    for item in catalog_items:
        if item.get("item_type") != "upgrade" or item.get("class_name") in SEASONAL_NAMES:
            continue
        counter_tags = item.get("counter_tags") or {}
        if not counter_tags:
            continue
        cost = item.get("cost")
        if max_cost is not None and isinstance(cost, int) and cost > max_cost:
            continue

        total_score = 0.0
        matched_threats: list[dict[str, Any]] = []
        countered_heroes: list[str] = []

        for tag, effectiveness in counter_tags.items():
            threat = threat_profile.get(tag)
            if not threat or threat["score"] <= 0:
                continue
            contribution = round(threat["score"] * float(effectiveness), 2)
            total_score += contribution
            matched_threats.append(
                {
                    "key": tag,
                    "label": threat["label"],
                    "short": threat["short"],
                    "severity": threat["severity"],
                    "threat_score": threat["score"],
                    "effectiveness": float(effectiveness),
                    "contribution": contribution,
                    "sources": threat["sources"],
                }
            )
            for hero_name in threat["heroes"]:
                if hero_name not in countered_heroes:
                    countered_heroes.append(hero_name)

        if total_score <= 0:
            continue

        matched_threats.sort(key=lambda t: t["contribution"], reverse=True)

        # Gentle preference bonus for the user's chosen build track (never overrides strong counters)
        if focus != "balanced" and item.get("slot_type") == focus:
            total_score *= 1.15

        # Slight efficiency bonus for multi-purpose counters
        if len(matched_threats) >= 2:
            total_score += 0.6 * (len(matched_threats) - 1)

        total_score = round(total_score, 2)
        phase_bucket = _infer_phase_bucket(item.get("tier"), cost)

        explanation = explainer.explain(
            item=item,
            matched_threats=matched_threats,
            countered_heroes=countered_heroes,
            phase_bucket=phase_bucket,
            build_focus=focus,
        )

        candidates.append(
            {
                "class_name": item["class_name"],
                "name": item["name"],
                "slot_type": item["slot_type"],
                "tier": item.get("tier"),
                "cost": cost,
                "is_active": bool(item.get("is_active")),
                "icon_url": item.get("icon_url") or "",
                "description": item.get("description") or "",
                "source": item.get("source") or "verified_baseline",
                "score": total_score,
                "priority": "must_buy" if total_score >= 10 else "high" if total_score >= 6 else "situational",
                "phase": phase_bucket,
                "matched_threats": matched_threats,
                "countered_heroes": countered_heroes,
                "explanation": explanation,
            }
        )

    candidates.sort(key=lambda c: (c["score"], -(c["cost"] or 9999)), reverse=True)
    top_recommendations = candidates[: max(1, limit)]

    # Group ranked threats descending for UI bar visualization
    ranked_threats = sorted(
        [t for t in threat_profile.values() if t["score"] > 0],
        key=lambda t: t["score"],
        reverse=True,
    )

    # Phase roadmap picks (Early / Mid / Late)
    phase_plan = {
        "early": [c["name"] for c in candidates if c["phase"] == "early"][:3],
        "mid": [c["name"] for c in candidates if c["phase"] == "mid"][:3],
        "late": [c["name"] for c in candidates if c["phase"] == "late"][:3],
    }

    return {
        "build_focus": focus,
        "max_cost": max_cost,
        "threats": ranked_threats,
        "threat_map": threat_profile,
        "recommendations": top_recommendations,
        "phase_plan": phase_plan,
        "total_candidates_evaluated": len(candidates),
    }
