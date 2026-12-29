# Deadlock Counterbuy

A free, open-source Deadlock counter-buying companion built with **Python + FastAPI + SQLite** and a purple and black esports web dashboard (zero Node.js required).

> **Core Principle:** Recommendations are chosen deterministically from verified Deadlock item effects and enemy threat signals—never invented by AI. The built-in explanation layer turns those verified facts into clear **Why**, **When**, and **Who** guidance.

---

## What It Does Right Now (v0.6.9 desktop release)

- **Made by Kayvee** | [Build status and remaining checks](docs/status.md)
- **Phase advice** - Compare early, mid and late counters, see enemy abilities and upgrade history, then save a local match snapshot. The phase is estimated from net worth or observed spend and can be overridden.
- **Resume My Game** - Reopen within three hours of the last saved change and confirm the match before resuming local observations. Scan a fresh scoreboard to update advice. [Recovery details](docs/status.md#resume-my-game-in-v069).
- **Deadlock updates** - The Windows app watches Steam build changes and refreshes catalog data while Deadlock is closed. See [sync behavior and limitations](docs/status.md#automatic-deadlock-data-updates-in-v052).
- **Counter Library** - Search the offline ability and item catalog. Compare early, mid and late counters for 44 playable heroes from the library or roster.
- **My Game** - Select your hero, then hold Tab and press F12 with Steam screenshot watching enabled. Check owned upgrades, enter available souls and remove incorrect observations.
- **Purchased items** - 173 offline shop icons, names and purchase counts. The purple dashboard and overlay share the same item artwork.
- **Hero abilities** - Offline icons and labels for 52 base kits. The screenshot reader accounts for respawn timers.
- **My Game** - Choose the enemy side and Watch Steam screenshots. Hold Tab and press the Steam screenshot key (default F12). You can also import a scoreboard. Local recommendations refresh with newly recognized items. Manual correction and optional Buy Plan lineup support remain available. [Instructions and limitations](docs/status.md).
- **No broadcast** - Import a full game screenshot locally for portrait recognition. Confirm the draft and optionally display it on the overlay. Experimental, no stat or item recognition.
- **Local discovery** - Enable Auto-detect and Save before joining. Launch Deadlock with logging to detect new lobby IDs outside Watch. The game writes console.log. See [setup and limitations](docs/status.md).
- **Watch search** - Manual tracking preserves the Auto-detect checkbox. Stop disables it. The companion shows the latest Watch check and observes a cooldown when the live API limits requests.
- **Custom games** - Enter a match ID directly or look it up by numeric party ID. Track Match saves a supplied account ID. Live stats still require a working Valve relay.
- **Live tracking** - Use Steam account, review your ID and save to auto-track indexed matches. Optional Record stats exports observed changes as JSONL before closing.
- **Game detection** - Steam launch status, broadcast connection and your presence in the roster appear separately. Auto-detection pauses when Steam reports Deadlock closed. If the relay never starts, the app checks once for a Watch roster snapshot and offers Live Draft for manual counters.
- **Roster and history** - View player names where available, local hero portraits, named upgrades and separate abilities. Load up to 20 recent matches for your saved account on demand.
- **Match ID Analyzer** — Fetches completed match metadata from `deadlock-api.com`, caches it in SQLite, filters out sold/upgraded items (`sold_time_s`), profiles enemy threats, and ranks the best counter-items by build focus and Soul budget.
- **Offline Demo Match** — Click **Load Demo Match** anytime to test the full analysis experience even without internet access.
- **Live Draft Counter Builder** — Pick up to 6 enemy heroes (and toggle enemy threat items you see them buy in-game) for instant counter-buy recommendations. Save, reload, and delete drafts locally in SQLite.
- **Standalone desktop companion** — A Tauri 2 Windows shell wraps the existing frontend and FastAPI backend. It manages one backend child process and includes an optional transparent, always-on-top overlay. Live match broadcasts stream as SSE from the public Deadlock API into the same FastAPI process.
- **Verified Counter Library** — Searchable catalog of synced/baseline shop upgrades with category badges (Weapon, Vitality, Spirit), tiers, Soul costs, and buy timings.
- **One-Click Live API Sync** — Syncs the latest heroes, abilities, items, icons, costs, and stats directly from `api.deadlock-api.com/v1/assets` while keeping curated counter relationships intact.
- **GitHub update checks** — Starting with 0.3.2, desktop builds check once at launch or on demand. Choose **Sync & Roadmap > Check for Updates > Install Update & Restart** between matches. Tauri verifies the signed installer and version before updating. Users on 0.3.1 need to run the new setup once. The source checkout retains its fast-forward code updater.

---

## Quick Start (Windows)

### Option 1: Double-click
Double-click **`start.bat`** — it installs any missing Python packages and opens `http://127.0.0.1:8000` in your browser.

### Option 2: Terminal
```powershell
python -m pip install -r requirements.txt
python run.py
```

### Tauri desktop (Windows)

The Tauri shell serves the existing frontend, starts one FastAPI child process, and stores SQLite data in the per-user application data directory. The overlay is an optional second Tauri window and shares the same backend WebSocket. Development can fall back to `python run.py`; release builds bundle the backend executable so users do not need Python.

Build prerequisites: Rust/Cargo, Tauri's Windows prerequisites (including WebView2 and MSVC build tools), Python with `requirements.txt`, and PyInstaller. From the repository root:

```powershell
cargo install tauri-cli --version "^2"
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --workpath work\pyinstaller --distpath src-tauri\backend-dist deadlock-backend.spec
cd src-tauri
cargo tauri build
```

The NSIS setup executable and update files are written to `src-tauri\target\release\bundle\`. Build outputs are local artifacts and are not committed to the repository.

The desktop shell selects a free loopback port at startup. Counterbuy imports local screenshots and does not capture the game or listen to keystrokes. There is no injection or game memory reading. In the Live Companion tab, enter a current match ID to start live tracking. Optional automatic discovery requires a SteamID3/account ID and checks the public active-match index every 20 seconds; that index only covers the top 200 watch-tab matches, so manual match ID is the fallback when the match is missing.

### Publishing Windows updates

Keep Cargo.toml, tauri.conf.json and backend/config.py versions in sync. Rebuild both components as above. From the repository root under the signing Windows account run:

```powershell
./scripts/sign-update.ps1 -KeyFile ../counterbuy-updater.key.dpapi -Notes "Summary of changes"
```

Publish setup and latest.json together on the latest public GitHub Release tagged vX.Y.Z. Use the installer name from the manifest URL. The signature is embedded in latest.json. Keep the DPAPI file outside Git and securely back up the signing material. Losing access to this Windows account or key can require a manual upgrade. The updater signature is separate from Windows Authenticode.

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

- **Automatic detection is best-effort:** The public active-match index is limited to the top 200 matches from Deadlock's watch tab. The optional 20-second lookup can miss a player's match; manual match ID remains available.
- **Public live broadcast limits:** Tracking uses the public API's live-demo SSE query. Its no-key match spectating limit is six new match IDs per IP per hour, and public spectator data can lag behind the game. The app keeps one live stream per selected player table and does not run a local parser service.
- **Broadcast coverage:** One controller stream supplies both teams, current upgrades, KDA, net worth, wallet, damage, healing and ultimate training. The timeline compares snapshots and labels observation time. It cannot identify why an item disappeared. Readiness and exact cooldowns remain unknown. The compact fallback ID index comes from the public /v1/assets heroes and items endpoints. Synced SQLite entries take precedence.
- **Rate limits & indexing delays:** Brand-new matches may take a short while to appear in community indexing. High traffic can return HTTP `503` with `Retry-After`; the backend handles retries and caches matches in SQLite.
- **Baseline vs. Live API data:** A verified offline baseline is bundled so the app works immediately. Click **Sync Live Deadlock API** inside the **Sync & Roadmap** tab whenever you want the latest patch numbers.
- **Performance** - See [measurements](docs/status.md#performance-and-next-work). Gameplay impact still needs a matched Deadlock session.
- The on-demand `/api/performance` endpoint reports FastAPI working set, CPU samples, backend event processing, recommendation duration, and WebSocket send counts without a sampling thread. Whole-app and GPU figures still require Windows measurements.
- **Performance acceptance criteria:** One backend process, no aggressive polling, changed-state WebSocket delivery, minimized rendering suppression, and event-triggered recommendation calculation. See [docs/performance-plan.md](docs/performance-plan.md).
- [Current implementation and verification report](docs/status.md)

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
├── src-tauri/
│   ├── src/main.rs         # Window and single backend-process lifecycle
│   ├── tauri.conf.json     # Desktop and installer configuration
│   └── capabilities/       # Scoped window controls
├── frontend/overlay.*      # Lightweight optional overlay window
├── tests/
│   └── test_counterbuy.py  # Unit & API integration tests
├── run.py                  # Single-command launcher
├── start.bat               # Windows double-click launcher
├── deadlock-backend.spec   # PyInstaller backend bundle
└── requirements.txt
```

## License
MIT — see [LICENSE](LICENSE).
