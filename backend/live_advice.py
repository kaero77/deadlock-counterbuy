"""Keep live purchase decisions independent from fast-changing wallet values."""

from .counter_engine import build_threat_profile, recommend_counter_items


def rank_enemies(enemies):
    rows = []
    for player in enemies:
        signals = sorted((s for s in build_threat_profile([player]).values() if s["score"]),
                         key=lambda s: -s["score"])
        if signals:
            rows.append({"hero": player.get("hero_name", "Unknown hero"),
                         "score": round(sum(s["score"] for s in signals), 2),
                         "reason": signals[0]["label"]})
    return sorted(rows, key=lambda row: -row["score"])


def score_live(enemies, catalog, owned, focus):
    available = [item for item in catalog if item["class_name"] not in owned]
    analysis = recommend_counter_items(enemy_players=enemies, catalog_items=available,
                                       build_focus=focus, limit=max(1, len(available)))
    ranked = analysis["recommendations"]
    analysis["recommendations"] = ranked[:8]
    analysis["enemy_ranking"] = rank_enemies(enemies)
    analysis.pop("threat_map", None)
    return analysis, ranked


def purchase_options(ranked, player):
    if not player or player.get("wallet") is None or "active_items" not in player:
        return None
    wallet = player["wallet"]
    choices = [item for item in ranked if (item.get("cost") or 0) > 0]
    def describe(item):
        return {"name": item["name"], "cost": item["cost"]} if item else None
    return {"best": describe(next(iter(choices), None)),
            "affordable": describe(next((item for item in choices if item["cost"] <= wallet), None))}
