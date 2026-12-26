# Deadlock Counterbuy

A free, open-source Deadlock counter-buying companion built with **Python + FastAPI + SQLite** and a dark charcoal/crimson esports web dashboard (zero Node.js required).

> **Core Principle:** Recommendations are chosen deterministically from verified Deadlock item effects and enemy threat signals—never invented by AI. The built-in explanation layer turns those verified facts into clear **Why**, **When**, and **Who** guidance.

---

## What It Does Right Now (v0.1.0)

- **Match ID Analyzer** — Fetches completed match metadata from `deadlock-api.com`, caches it in SQLite, filters out sold/upgraded items (`sold_time_s`), profiles enemy threats, and ranks the best counter-items by build focus and Soul budget.
- **Offline Demo Match** — Click **Load Demo Match** anytime to test the full analysis experience even without internet access.
- **Live Draft Counter Builder** — Pick up to 6 enemy heroes (and toggle enemy threat items you see them buy in-game) for instant counter-buy recommendations. Save, reload, and delete drafts locally in SQLite.
- **Verified Counter Library** — Searchable catalog of synced/baseline shop upgrades with category badges (Weapon, Vitality, Spirit), tiers, Soul costs, and buy timings.
- **One-Click Live API Sync** — Syncs the latest heroes, abilities, items, icons, costs, and stats directly from `api.deadlock-api.com/v1/assets` while keeping curated counter relationships intact.
- **Built-In GitHub Auto-Updater** — Checks `kaero77/deadlock-counterbuy` for new commits, shows incoming changes, safely applies fast-forward updates (`git pull --ff-only`) without touching your SQLite database, and offers a one-click **Restart & Reload**.

---

## Quick Start (Windows)

### Option 1: Double-click
Double-click **`start.bat`** — it installs any missing Python packages and opens `http://127.0.0.1:8000` in your browser.

### Option 2: Terminal
```powershell
python -m pip install -r requirements.txt
python run.py
```

### Run Automated Tests
```powershell
python -m unittest discover -s tests -v
```

---

## Verified APIs Used

No paid services or API keys are required for basic use.

| Purpose | Endpoint |
| :--- | :--- |
| Heroes asset data | `GET https://api.deadlock-api.com/v1/assets/heroes` |
| Items, abilities & upgrades | `GET https://api.deadlock-api.com/v1/assets/items` |
| Match metadata | `GET https://api.deadlock-api.com/v1/matches/{match_id}/metadata` |
| Active matches list | `GET https://api.deadlock-api.com/v1/matches/active` |
| Hero stats analytics | `GET https://api.deadlock-api.com/v1/analytics/hero-stats` |
| OpenAPI spec | `https://deadlock-api.com/openapi.json` |

Optional environment variables:
- `DEADLOCK_API_KEY` — optional key for higher rate limits on `deadlock-api.com`.
- `DEADLOCK_PORT` — change local server port (default: `8000`).
- `DEADLOCK_NO_BROWSER=1` — disable auto-opening the browser.

---

## Honest Limitations & Live Tracking Roadmap

- **No native Valve GSI:** Unlike CS2 and Dota 2, Deadlock does not currently ship a built-in local Game State Integration config.
- **Rate limits & indexing delays:** Brand-new matches may take a short while to appear in community indexing. High traffic can return HTTP `503` with `Retry-After`; the backend handles retries and caches matches in SQLite.
- **Baseline vs. Live API data:** A verified offline baseline is bundled so the app works immediately. Click **Sync Live Deadlock API** inside the **Sync & Roadmap** tab whenever you want the latest patch numbers.
- **Future Phases:**
  - *Phase 4A:* Active match polling via `GET /v1/matches/active`.
  - *Phase 4B:* Real-time overlay integration via **Overwolf Game Events Provider** (`match_info.roster` and `match_info.items`).
  - *Phase 4C:* Passive, second-monitor screen capture/OCR research (strictly no code injection, no memory reading, no gameplay automation).

---

## Project Structure

```text
deadlock-counterbuy/
├── backend/
│   ├── config.py           # Verified API URLs & threat definitions
│   ├── database.py         # SQLite schema & connection helpers
│   ├── deadlock_client.py  # Async API client with 503/Retry-After handling
│   ├── seed_data.py        # Verified baseline heroes, items & demo match
│   ├── sync_service.py     # Seeding & live asset sync into SQLite
│   ├── counter_engine.py   # Match parser, threat profiler & counter scorer
│   ├── explainer.py        # Grounded explanation layer (pluggable for local AI)
│   └── main.py             # FastAPI app & REST routes
├── frontend/
│   ├── index.html          # Dashboard markup (no Node.js required)
│   ├── styles.css          # Dark charcoal + crimson esports theme
│   └── app.js              # Interactive frontend logic
├── tests/
│   └── test_counterbuy.py  # Unit & API integration tests
├── run.py                  # Single-command launcher
├── start.bat               # Windows double-click launcher
└── requirements.txt
```

## License
MIT — see [LICENSE](LICENSE).
