"""Configuration constants for Deadlock Counterbuy.

All external endpoints are verified public routes from deadlock-api.com:
- Assets API: https://api.deadlock-api.com/v1/assets/
- Core REST API: https://api.deadlock-api.com/v1/
- OpenAPI spec: https://deadlock-api.com/openapi.json
"""

from pathlib import Path
import os

APP_NAME = "Deadlock Counterbuy"
APP_VERSION = "0.5.2"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DEADLOCK_DATA_DIR", str(ROOT_DIR / "data")))
FRONTEND_DIR = ROOT_DIR / "frontend"
DB_PATH = Path(os.getenv("DEADLOCK_DB_PATH", str(DATA_DIR / "deadlock_counterbuy.db")))

# Verified community Deadlock API base URLs (no paid key required for basic access)
# Note: assets.deadlock-api.com was retired; live assets are served from /v1/assets
ASSETS_API_BASE = os.getenv("DEADLOCK_ASSETS_API_BASE", "https://api.deadlock-api.com/v1/assets")
CORE_API_BASE = os.getenv("DEADLOCK_CORE_API_BASE", "https://api.deadlock-api.com/v1")

# Optional API key for higher rate limits on deadlock-api.com (free/optional)
DEADLOCK_API_KEY = os.getenv("DEADLOCK_API_KEY", "").strip()

# HTTP client behavior
HTTP_TIMEOUT_SECONDS = float(os.getenv("DEADLOCK_HTTP_TIMEOUT", "15"))
HTTP_MAX_RETRIES = int(os.getenv("DEADLOCK_HTTP_MAX_RETRIES", "2"))
MATCH_CACHE_TTL_SECONDS = int(os.getenv("DEADLOCK_MATCH_CACHE_TTL", "3600"))
USER_AGENT = f"DeadlockCounterbuy/{APP_VERSION} (open-source companion)"

# Verified current Deadlock shop cost tiers (in Souls)
TIER_COSTS = {
    1: 800,
    2: 1600,
    3: 3200,
    4: 6400,
}

# Canonical threat identifiers used by the deterministic counter engine
THREAT_LABELS = {
    "healing_sustain": {
        "label": "Healing & Sustain",
        "short": "Sustain",
        "description": "High health regeneration, lifesteal, or self-healing abilities/items.",
    },
    "bullet_dps": {
        "label": "Bullet DPS & Gun Carries",
        "short": "Gun DPS",
        "description": "Sustained weapon damage, high fire rate, or bullet-scaling carries.",
    },
    "spirit_burst": {
        "label": "Spirit Burst Damage",
        "short": "Spirit Burst",
        "description": "Heavy ability damage spikes and high spirit-power scaling.",
    },
    "channeled_ult": {
        "label": "Channeled Ultimates",
        "short": "Channels",
        "description": "Dangerous channeled abilities that can be interrupted by stuns or silence.",
    },
    "airborne": {
        "label": "Airborne / Flying Threats",
        "short": "Airborne",
        "description": "Heroes who fight from the air and take bonus stun duration from Knockdown.",
    },
    "cc_debuffs": {
        "label": "Debuffs, DOTs & Slows",
        "short": "Debuffs",
        "description": "Sticky bombs, bleeds, burns, slows, and stacking negative status effects.",
    },
    "tank_high_hp": {
        "label": "High-HP Frontliners",
        "short": "Frontline",
        "description": "Durable bruisers and tanks that survive extended teamfights.",
    },
    "ability_reliant": {
        "label": "Ability-Reliant Casters",
        "short": "Casters",
        "description": "Heroes who depend heavily on casting ability combos to stay effective.",
    },
}
