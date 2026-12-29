"""Phase-specific options alongside the existing team counter ranking."""
import json
from functools import lru_cache
from statistics import median

from .config import FRONTEND_DIR
from .database import utc_now_iso
from .live_tracking import asset_index


# Primary enemy skill addressed by each early/mid/late tactic, in kit order.
SKILLS = {
    1: "334", 2: "144", 3: "424", 4: "134", 6: "213", 7: "344", 8: "324",
    10: "344", 11: "144", 12: "344", 13: "343", 14: "344", 15: "324",
    16: "124", 17: "124", 18: "114", 19: "114", 20: "142", 25: "334",
    27: "134", 31: "124", 35: "324", 50: "134", 52: "334", 58: "324",
    60: "134", 63: "124", 64: "124", 65: "324", 66: "324", 67: "124",
    69: "334", 72: "324", 76: "234", 77: "324", 78: "124", 79: "144",
    80: "314", 81: "334", 84: "124", 85: "134", 86: "334", 87: "133", 88: "144",
}
PHASES = ("early", "mid", "late")


@lru_cache(maxsize=1)
def plans():
    return json.loads((FRONTEND_DIR / "abilities/matchups.json").read_text("utf8"))


@lru_cache(maxsize=1)
def recipes():
    return {v[0]: v for v in asset_index()["items"].values() if v[2] == "upgrade"}


@lru_cache(maxsize=1)
def standard_items():
    rows = json.loads((FRONTEND_DIR / "item-templates.json").read_text("utf8"))
    return frozenset(row[0] for row in rows)


def phase_hint(enemies):
    worth = [p["souls"] for p in enemies if isinstance(p.get("souls"), (float, int)) and p["souls"] > 0]
    values = [sum(i.get("cost") or 0 for i in p.get("active_items", [])) for p in enemies]
    spent = [v for v in values if v > 0]
    use_worth = len(worth) >= 3
    sample = worth if use_worth else spent
    if len(sample) < 3:
        return None, "Need 3 enemy builds"
    amount = median(sample)
    return ("late" if amount >= 25000 else "mid" if amount >= 10000 else "early",
            "Enemy net worth" if use_worth else "Visible enemy purchases")


@lru_cache(maxsize=512)
def components(code):
    """All earlier tiers, including intermediate purchases missed between scans."""
    pending = [code]
    seen = set()
    while pending:
        item = pending.pop()
        if item not in seen and item in recipes():
            seen.add(item)
            pending.extend(recipes()[item][5])
    return frozenset(seen - {code})


def covered_items(owned):
    return set(owned).union(*(components(k) for k in owned))


def credit_parts(code, owned):
    # Never credit a component twice if a stale scan lists both tiers.
    found = components(code).intersection(owned)
    return sorted(found.difference(*(components(k) for k in found)))


def build_preference(buyer_id, owned, focus):
    # Gentle tie-breakers only. Keep manual focus and high threat scores dominant.
    preference = focus
    if focus == "balanced":
        counts = {slot: sum(1 for key in owned if key in recipes() and recipes()[key][3] == slot)
                  for slot in ("weapon", "vitality", "spirit")}
        lead = max(counts, key=counts.get)
        if counts[lead] >= 2 and list(counts.values()).count(counts[lead]) == 1:
            preference = lead
        elif buyer_id in (3, 7, 8, 13, 14, 17, 52, 58, 65, 78):
            preference = "weapon"
        elif buyer_id in (6, 18, 19, 20, 25, 35, 64, 66, 72, 80, 84):
            preference = "vitality"
        elif buyer_id in SKILLS:
            preference = "spirit"
    return preference


def phase_advice(analysis, enemies, buyer_id, owned, focus, patch):
    owned = set(owned)
    index = asset_index()
    hero = index["heroes"].get(str(buyer_id), [None, ""])[1]
    preference = build_preference(buyer_id, owned, focus)
    covered = covered_items(owned)
    weights = {p["hero"]: p["score"] for p in analysis.get("enemy_ranking", [])}
    choices = {phase: {} for phase in PHASES}
    blocked = set(patch.get("affected", [])) | set(patch.get("retired", []))
    unavailable = set(patch.get("removed", [])) | patch.get("records", {}).keys()
    for player in enemies:
        ident = player.get("hero_id")
        key = str(ident)
        if ident not in SKILLS or key in blocked:
            continue
        match = plans()[key]
        for slot, (item_id, tip) in enumerate(match["plan"]):
            if str(item_id) in unavailable:
                continue
            code, name, _, kind, cost, _ = index["items"][str(item_id)]
            if code in covered or not cost:
                continue
            used = credit_parts(code, owned)
            credit = sum(recipes()[k][4] or 0 for k in used)
            if not 0 < credit < cost:
                credit, used = 0, []
            ability = index["kits"][key][int(SKILLS[ident][slot])-1]
            entry = choices[PHASES[slot]].setdefault(code, dict(
                name=name, class_name=code, cost=cost-credit, credit=credit,
                ingredients=[recipes()[k][1] for k in used],
                reasons=[], weight=0, preferred=kind == preference))
            entry["reasons"].append(dict(hero=match["name"], ability=ability, tip=tip))
            entry["weight"] += 1 + weights.get(player.get("hero_name"), 0)
    def priority(row):
        fit = (1.12 if row["preferred"] else 1) * (1.08 if row["credit"] else 1)
        return (-row["weight"] * fit, row["cost"])
    return dict(hero=hero, preference=preference,
                options={k: sorted(v.values(), key=priority) for k, v in choices.items()})


def inventory_events(before, after, inferred=None):
    old = {i["class_name"]: i["name"] for i in before}
    new = {i["class_name"]: i["name"] for i in after}
    major = {i["class_name"] for i in after if (i.get("cost") or 0) >= 6400}
    removed = old.keys() - new.keys()
    events = []
    for key in new:
        if key in old:
            continue
        parts = sorted(components(key) & removed)
        if parts:
            events.append("Upgraded " + ", ".join(old[k] for k in parts) + " → " + new[key])
            removed.difference_update(parts)
        else:
            events.append(("Major purchase · " if key in major else "Added ") + new[key])
    return events + [("Likely sold " if inferred and k in inferred else "Removed ") + old[k] for k in sorted(removed)]


def local_timeline(previous, players, inferred=None):
    if not players or previous.get("source") != "local_game":
        return []
    old = {p["hero_id"]: p["active_items"] for p in previous.get("players", [])}
    events = []
    for p in players:
        before = old.get(p["hero_id"])
        if before is None:
            continue
        for text in inventory_events(before, p["active_items"], (inferred or {}).get(p["hero_id"])):
            events.append(dict(hero=p["hero_name"], event=text, time=utc_now_iso()))
    return (events + previous.get("timeline", []))[:60]
