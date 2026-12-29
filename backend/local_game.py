"""Local-only observations. No match, player, or broadcast API calls."""
import json
import re
from functools import lru_cache
from pathlib import Path

from . import coach
from .live_advice import score_live
from .live_tracking import asset_index, fill_live_ids
from .sync_service import load_lookup_maps


def normalized(name):
    return re.sub(r"[^a-z0-9]", "", name.casefold().replace("&", "and"))


def buy_plan_event(line):
    """Only accept a Buy Plan diagnostic. Discard everything except known heroes."""
    prefix, tag, body = line.partition(b"[BuyPlan] ")
    if not tag or len(prefix) > 100 or re.search(rb"chat|say|<|>", prefix, re.I):
        return None
    text = body.decode("utf8", "ignore").strip()
    if text.startswith(("новый матч", "new match")):
        return ()
    m = re.match(r"(?:план|plan): [^|]{1,60}? vs ([^|]{1,200}) \|", text, re.I)
    if not m:
        return None
    lookup = {normalized(name): int(key) for key, (_, name) in asset_index()["heroes"].items()}
    lookup["doorman"] = lookup.get("thedoorman")
    ids = [lookup.get(normalized(name)) for name in m[1].split(",")]
    if len(ids) > 6:
        return None
    return tuple(dict.fromkeys(i for i in ids if i)) or None


@lru_cache(maxsize=1)
def stats():
    return json.loads(Path(__file__).with_name("local_stats.json").read_text(encoding="utf8"))


def local_tags(code):
    # Conservative heuristics for observed shop stats, only when no curated tags exist.
    s = stats().get(code, {})
    tags = {}
    if s.get("BonusFireRate", 0) >= 8 or s.get("BaseAttackDamagePercent", 0) >= 10:
        tags["bullet_dps"] = 1
    if s.get("TechPower", 0) >= 10:
        tags["spirit_burst"] = 1
    if s.get("BonusHealth", 0) >= 200:
        tags["tank_high_hp"] = 1
    if s.get("BulletLifestealPercent", 0) or s.get("BonusHealthRegen", 0) >= 2:
        tags["healing_sustain"] = 1
    if s.get("SlowPercent", 0) >= 10:
        tags["cc_debuffs"] = 1
    # Secondary shop stats get less weight than explicit threat profiles.
    def has(*fields):
        return any(s.get(field) for field in fields)
    if has("BonusClipSizePercent", "BonusBulletSpeedPercent", "BulletArmorReduction",
           "BulletResistReduction", "CloseRangeBonusWeaponPower"):
        tags.setdefault("bullet_dps", .5)
    if has("BonusAbilityCharges", "CooldownReduction", "BonusAbilityDurationPercent"):
        tags.setdefault("ability_reliant", .65)
    if has("AbilityLifestealPercentHero"):
        tags.setdefault("healing_sustain", 1)
    if has("StunDuration", "MovementSpeedSlow", "FireRateSlow", "HealAmpReceivePenaltyPercent"):
        tags.setdefault("cc_debuffs", .8)
    if has("MagicResistReduction", "BonusSpirit", "SpiritPower"):
        tags.setdefault("spirit_burst", .65)
    return tags


# One bounded bonus per identified enemy. Require two separate purchases.
PAIRS = (
    ("healing_sustain", "Weapon lifesteal", "BulletLifestealPercent", 1, "BonusFireRate", 8),
    ("healing_sustain", "Spirit lifesteal", "AbilityLifestealPercentHero", 1, "TechPower", 10),
    ("spirit_burst", "Frequent spirit damage", "TechPower", 10, "CooldownReduction", 8),
    ("spirit_burst", "Extra ability charges", "TechPower", 10, "BonusAbilityCharges", 1),
    ("bullet_dps", "Sustained fire", "BonusFireRate", 8, "BonusClipSizePercent", 20),
)


@lru_cache(maxsize=1)
def item_ids():
    return {v[0]: k for k, v in asset_index()["items"].items()}


def combination(keys, excluded=(), patch=None):
    patch = patch or {}
    eligible = sorted(key for key in set(keys).difference(excluded)
                      if key in stats() and key in coach.standard_items()
                      and item_ids().get(key) not in patch.get("records", {})
                      and item_ids().get(key) not in patch.get("removed", ()))
    for tag, label, first, minimum, second, threshold in PAIRS:
        for left in eligible:
            if stats()[left].get(first, 0) < minimum:
                continue
            for right in eligible:
                if right == left or stats()[right].get(second, 0) < threshold:
                    continue
                if right in coach.components(left) or left in coach.components(right):
                    continue
                return dict(tag=tag, label=label, items=[coach.recipes()[k][1] for k in (left, right)])
    return None


def analyze_local(conn, builds, focus, owned=(), team=1, combinations=None):
    if not builds:
        return [], {}, []
    observed = {key for keys in builds.values() for key in keys}
    heroes, hero_classes, items, item_classes = load_lookup_maps(conn, observed=observed)
    fill_live_ids(heroes, hero_classes, items, item_classes)
    by_code = {v["class_name"]: v for v in items.values() if v["item_type"] == "upgrade"}
    players = []
    for ident, keys in builds.items():
        hero = heroes.get(ident, {})
        inventory = []
        for key in keys:
            item = by_code.get(key)
            if item:
                inventory.append({"name": item["name"], "class_name": key, "cost": item.get("cost"), "tier": item.get("tier"),
                                  "threat_tags": item.get("threat_tags") or local_tags(key)})
        players.append({"combination": (combinations or {}).get(ident),
                        "account_id": f"local-{ident}", "hero_id": ident, "hero_name": hero.get("name", f"Enemy slot {-ident}" if ident < 0 else "Enemy items"),
                        "abilities": asset_index().get("kits", {}).get(str(ident), []),
                        "hero_threat_tags": hero.get("threat_tags") or {}, "team_name": "Enemy",
                        "team": team, "active_items": inventory, "player_name": "Local observation"})
    if not players:
        return [], {}, []
    analysis, ranked = score_live(players, list(item_classes.values()), set(owned), focus)
    return players, analysis, ranked
