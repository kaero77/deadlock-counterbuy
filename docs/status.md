# Deadlock Counterbuy | Windows v0.6.9 | Made by Kayvee

[Release and installer](https://github.com/kayveez/deadlock-counterbuy/releases/tag/v0.6.9) · [Source](https://github.com/kayveez/deadlock-counterbuy/tree/codex/tauri-desktop-foundation)

If you have v0.3.2 or newer, open Sync & Roadmap, choose Check for Updates and then Install Update & Restart between matches. Earlier versions need the setup executable once. The release signature verifies the updater download. It is separate from Windows publisher signing.

## Resume My Game in v0.6.9

- If Counterbuy closes during a match, reopen it and choose **Resume match** within three hours of the last saved change. Check the time and enemy count first. Use **Discard** if you have moved on. New observations replace a pending save.
- The roster starts empty until you choose. Resume restores local enemy builds, your scanned purchases, review flags, corrections and up to 60 timeline entries. Counterbuy recomputes advice. Check the selected hero, restart the Steam watcher if needed and scan a fresh scoreboard with Tab and F12.
- The desktop and overlay label restored advice until a fresh scoreboard arrives. Clear observations or exit My Game between matches. Counterbuy also clears observations when it detects Deadlock closing.
- One local SQLite save holds observations and a screenshot fingerprint. It excludes image files, account IDs, player names, the wallet, manual phase selection and public broadcasts. Steam manages the screenshots it saves separately. Recovery starts with this version. Install between matches.

**Verification** — 69 Python tests and seven JavaScript suites passed. A forced shutdown of the packaged backend using an isolated database preserved a corrected purchase and its timeline. Clearing the roster prevented recovery after the next restart. Headless Edge with a simulated desktop bridge confirmed the resume prompt, side and hero selection, fresh-scan indicator, purchase edits and overlay budget changes. The later of two replayed scoreboards matched 48 enemy purchases and 24 ability entries, with three purchases marked for review. Other matches and layouts can differ. No new in-game resource measurement was taken for this release.

## Safer scans and enemy builds in v0.6.8

- Enemy priority now names item combinations on a single hero, including rapid fire with a larger magazine and spirit damage with cooldown reduction. The team counter ranking gets one small bonus per hero. Items marked Review or Check sale are excluded from the bonus.
- My Game checks for the Tab ability row before reading an inventory. If the row is missing, the app keeps the last roster. Auto needs at least two matches without review flags among the three required purchases.
- Catalog sync now decodes item records individually. The healing rules distinguish health and anti-heal descriptions from healing effects.
- Rapid match resets now get unique session IDs so the previous wallet and phase can be cleared reliably.

**How it works** — The five local pairing rules check weapon lifesteal with fire rate, spirit lifesteal with spirit power, spirit power with cooldown reduction or extra charges, and fire rate with magazine capacity. The first supported pair adds 0.5 to the corresponding threat. Both purchases must be distinct and neither may be a component of the other. Changed or removed patch records are excluded. This is a heuristic and does not measure combat damage.

**Checks** — 63 Python tests and seven JavaScript suites passed. Edge replays retained all six enemy names and the expected one early purchase and 48 mid-game purchases at four sizes from 720p to 1440p. A blank image left the prior roster unchanged. The test used resized copies of supplied screenshots. Custom HUD layouts still need independent testing.

**Sync memory** — In a local fixture comparison, Python private resident memory at the end of the SQLite write was 55.62 MiB with the new reader and 65.75 MiB with full-list decoding. The runs took 0.60 and 0.41 seconds respectively through the write. Both produced identical hero and item row hashes excluding timestamps. This comparison samples only the backend at specific steps.

**Windows measurements** — Temporary database after catalog sync, Deadlock closed. Private resident memory is summed across Counterbuy, WebView2 and Python at the end of each interval. CPU is averaged across logical processors.

| State | Seconds | CPU | Private resident MiB |
| --- | ---: | ---: | ---: |
| Desktop open | 12 | 0.008% | 156.3 |
| Minimised | 12 | 0.033% | 84.3 |
| Six full enemy inventories | 10 | 0.000% rounded | 138.4 |
| Changing inventory once per second | 10 | 0.341% | 155.2 |

Open-window memory remains above target. WebView2 accounted for 79.5 MiB, the backend 69.3 MiB and Rust 7.5 MiB. The earlier open-window sample was 162.1 MiB. Twelve local recommendation calls averaged 6.245 ms and peaked at 7.647 ms. These short standalone runs do not establish performance during gameplay. The packaged test also verified the new session ID format.

## Personal inventory and duplicate scans in v0.6.7

- Open My inventory under My Game after scanning with your hero selected or detected. Add, replace or remove purchases to update upgrade costs and counter advice. A newer scan can change your inventory again.
- Repeating the most recent screenshot with the same hero and side keeps manual corrections. Replace from next scan deliberately bypasses this protection.
- With 12 recognized items, the desktop and overlay prioritise upgrades that use owned components. Other phase picks show when you need a free slot.

**Checks** — 58 Python tests and seven JavaScript suites passed. The Edge replay of the supplied match confirmed 48 enemy purchases and 24 ability entries. Adding, replacing and removing Wraith's items worked. Replaying the last frame preserved both personal and enemy corrections. The window and overlay responded to wallet changes. Duplicate detection uses the most recent scanned scoreboard fingerprint in the current session. It does not keep the screenshot.

**Windows measurements** — Standalone test build with a temporary database and synthetic inventory data. Deadlock was closed. CPU is averaged across logical processors. Memory is private resident memory across the process tree at the end of each interval.

| State | Seconds | CPU | Private resident MiB |
| --- | ---: | ---: | ---: |
| Desktop open | 12 | 0.024% | 162.1 |
| Minimised | 12 | 0.016% | 87.7 |
| Six full enemy inventories | 10 | 0.049% | 144.7 |
| Overlay and companion open | 8 | 0.085% | 203.2 |

The open desktop exceeded the 150 MB target. WebView2 used 81.9 MiB, Python 72.4 MiB and the Rust shell 7.9 MiB. The overlay sample had 123.6 MiB in WebView2. Twelve local recommendation calls averaged 5.373 ms. The window was minimised during the changing-build sample, so that interval is excluded. These samples do not establish in-game performance.

## Team detection, purchase review and budget advice in v0.6.6

- In My Game choose My hero → Auto · match my items, then hold Tab and press F12 with Steam watching enabled. Auto compares the bottom-left HUD inventory with both teams. It needs at least three distinct matches, 75% coverage and a lead of two. For the opening minutes, unusual HUD layouts or ambiguous results, select your hero manually. Manual side remains the default.
- Select Review beside an uncertain enemy item to confirm or replace it. Unconfirmed readings still influence advice. Later scans can flag the item again. Use × for removals.
- Enter available souls and choose a phase. Next purchase and the compact overlay now share an affordable phase pick, savings toward a higher priority target and a matchup reason when available. Wallet edits do not rerun the engine.
- Inspect tier borders and hover over a purchase or ability for guide details. Sync & Roadmap → Diagnostics reports on-demand backend resources, recommendation time, messages and the latest scan time.
- A stalled scanner times out and restarts on the next screenshot. Catalog validation now counts standard items separately from archived holiday items.

**Validation** — 57 Python tests and seven JavaScript suites passed. Headless Edge replayed the supplied 0:49 and 15:57 frames at 1280×720, 1600×900, 1920×1080 and 2560×1440. The opening test selected Wraith manually and found only Melee Lifesteal on Calico. Auto matched Wraith at 15:57 and the six heroes and 48 enemy purchase names matched the expected roster at all four sizes. These were scaled copies of the same images. Other matches, native display settings and modified HUDs remain unverified.

**Performance** — The existing Rust desktop host and on-demand recognition worker remain in place. In one simulated desktop run the diagnostics panel reported a 1,538 ms scan and 4.678 ms average local recommendation time. These timings include test environment effects. We have no comparable full desktop memory measurement or evidence that moving recognition into Rust would improve idle usage. No FPS testing was performed.

## Library and startup in v0.6.5

- The desktop window shows the Counterbuy logo while restoring your saved Live Companion mode. The web dashboard still opens on Match Analyzer.
- The guide opens on playable heroes. Switch to Abilities or Scannable items for separate results. The shop filters now sit beside the shop list.
- The standard shop, picker, recommendations and screenshot scanner exclude 69 Christmas items. Archived purchases retain their names and icons. No saved data is deleted.

**Checks** — 55 Python tests and seven JavaScript suites passed. Headless Edge with a simulated desktop bridge and delayed settings showed My Game on the first visible dashboard frame. The synced fixture returned 44 playable heroes and 173 standard shop items. The supplied early and mid-game scoreboard sequence matched all 48 expected enemy items and displayed 24 kit abilities. The scanner flagged Spirit Snatch, Guardian Ward and Healing Rite for review. This test covers the supplied screenshots. Native startup on the installed Windows copy remains unverified.

## Match changes and purchase advice in v0.6.4

**New matches**. The log listener and game exit still clear the live session. With Steam watching enabled, the app can also detect a new match from two distinct screenshots within two minutes. Both must show the same complete lineup with at least four heroes absent from the prior six. Keep the same enemy side, or choose your hero to verify the side. The first scan prompts for another Tab + F12 and keeps the old roster. Confirmation starts a fresh timeline, phase and wallet. Imported images never trigger this shortcut. Use Clear observations for similar teams. Save any wanted snapshot before the next match.

**Personalized advice**. Balanced team recommendations and phase options now share the same preference from your observed build or hero. Your explicit focus takes precedence. Recommendations exclude lower tiers already incorporated into upgrades. Upgrade prices use known components without double credit, and phase cards show the savings. Upgrades get an 8% phase ranking preference in addition to the existing 12% category preference. Uncertain scans of your inventory keep earlier items when space allows.

**Purchase tracking**. The timeline recognizes skipped intermediate upgrades. A likely single sale needs three distinct clear scans with two retained purchases. A pair needs four with three retained purchases. The same observed build must remain stable throughout. Larger gaps and ambiguous scans need manual review. Use × to remove mistaken observations.

**Scanner**. The scanner checks horizontal as well as vertical alignment. Review flags uncertain inventories and close item matches. These readings can still influence recommendations but cannot confirm sales for that hero. Grid clear means no warning was triggered. A screenshot cannot establish exact sales, cooldowns or cast history.

**Resources and validation**. The watcher starts without loading a recognition worker. Performance mode releases it after each scan. Other modes release it after 45 idle seconds. While active, the worker can reuse the last result for an identical frame and hero/side selection. It keeps no screenshot in this cache. An isolated Edge test verified idle release and restart. No new whole-app memory benchmark was taken. The 150 MB target remains unconfirmed. All 54 Python tests and seven JavaScript suites passed. Replaying both sides of the three supplied boards preserved the previous counts, including 48 enemy and 52 friendly purchases at 15:57.

## Scoreboard recognition in v0.6.3

The scanner detects the vertical position of each inventory separately and compares icon details at multiple offsets. When a portrait is ambiguous, a local check compares the small English hero label with the 44 playable names. It runs only on requested screenshots. It does not read account names, record the game, or access game memory.

The 15:57 JPEG replay in Edge against the local backend returned 48 enemy purchases. The six counts were Violet 8, Apollo 8, Viscous 9, Calico 7, Rem 8 and Grey Talon 8. Viscous had Mystic Shot and Battle Vest. Calico had Torment Pulse and Spirit Snatch. Selecting the other side returned 52 purchases across Bebop, Infernus, Shiv, Deadman Danny, Solomon and Wraith. The two earlier JPEGs were also replayed on both sides. The enemy counts stayed at one and 21.

The catalog includes 173 standard and 69 event purchases. All 242 have local icons and can be selected under **Manual scans & settings**. Select the enemy and the missed purchase, then choose **Add to selected enemy**. Remove mistakes with ×. White Elephant and White Elephant Gift share artwork. Six Geese A Laying and its Hatched variant also share artwork. Use the picker for these pairs. Event items have no dedicated curated counter plans. Advice uses supported hero and item signals only.

Validation included 50 Python tests and seven JavaScript suites. Synthetic tests covered every playable portrait and 238 individually distinguishable purchase templates, with the four ambiguous items withheld. All 44 portraits, 176 base ability pictures and 242 purchase icons decoded. The guide contains 437 ability records including variants. Base abilities describe the recognized hero's kit. The scanner does not infer casts, levels or cooldowns from these pictures. The examples cannot establish perfect accuracy for other HUD layouts, languages, game effects or future artwork.

## Scoreboard recognition in v0.6.2

If an older scan contains incorrect observations, select **Replace from next scan** and import a clear scoreboard or use Tab + F12 with Steam watching enabled. This applies once. A replacement needs all six enemy heroes and removes items the scanner cannot read. A changed lineup or enemy side also resets the timeline. Save a snapshot first if you need the history. In normal mode a conflicting hero in an assigned slot triggers a warning instead of silently mixing lineups.

Previously seen items missing from a recognized enemy's latest scan appear separately from the purchase count. They still influence advice until removed, upgraded, replaced or marked as likely sold. Use × for a single correction. This preserves observations when a scan is blurry.

The scanner now uses the item grid independently of portrait spacing, checks square boundaries against the scenery behind translucent slots and requires a close artwork match for weak boundaries. It masks transparent portrait regions and excludes an internal test hero sharing Calico's art.

Two 1920 × 1080 JPEGs were replayed in Edge against the local API. The early frame identified Violet, Apollo, Viscous, Calico, Rem and Grey Talon. Only Calico had a visible purchase, Melee Lifesteal. An injected stale item moved to the previous section and disappeared after one replacement scan. The earlier scoreboard returned six enemies including Shiv, 21 item icons and 24 abilities. The scanner also recognized 173 bundled item templates on synthetic native grids and covered all 72 slots in a full synthetic lineup. These checks do not establish perfect recognition for every HUD scale, overlay or game patch. No game screenshots were included in the release.

## Inventory and overlay in v0.6.1

Hold Tab and take a Steam screenshot with F12 while watching, or import a scoreboard. Counterbuy can now mark **Likely sold** and update recommendations when three distinct clear scans show the same item missing. Each scan must recognize the same hero, slot and side, at least two previously observed purchases and no other unexplained missing item. Unidentified item edges, blank builds, manual edits and uncertain portraits interrupt the sequence. Reimporting the same pixels cannot advance it. The app keeps only short fingerprints in memory for pending sales. The scanner does not store the frames. Steam retains screenshots as usual.

This is an inference. An item that reappears returns to the build. For small inventories or unclear scans use × to confirm removal. Known upgrades still replace their components immediately. A full set of 12 detected items still takes priority over older observations. Clear observations between matches.

The Rust shell now shows the overlay directly after restoring its position, without waiting on a hidden web page. Startup reuses the successful readiness response, and SQLite uses a partial index for counter counts. The scan worker releases its large canvas backing store before matching portraits and items.

49 Python tests and seven JavaScript suites passed. A headless Edge replay of the supplied scoreboard showed six enemies including Shiv, 21 purchased item icons and 24 abilities. Two inventories passed the stricter sale check on that frame. Synthetic tests covered repeated frames, missed portraits, incomplete builds, sales and reappearance.

### Windows checks for v0.6.1

Deadlock was closed. CPU is averaged across logical processors for the interval. Memory is the process tree at the end of the interval, including the Rust shell, one FastAPI backend and WebView2. Summed working sets can count shared pages multiple times. Cached startup used a separate launch.

| State | Seconds | CPU | Private resident MiB | Summed working sets MiB | Private committed MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Open after catalog sync | 12 | 0.024% | 155.2 | 429.6 | 324.4 |
| Minimized | 12 | 0.057% | 86.7 | 157.9 | 330.7 |
| Restored with 72 simulated purchases | 10 | 0.019% | 140.3 | 282.5 | 359.3 |
| Ten changes to purchases | 10 | 0.283% | 154.2 | 308.6 | 376.1 |
| Open with cached catalog | 6 | 0.049% | 139.1 | 409.0 | 298.7 |
| Overlay opening with 72 purchases | 3 | 0.615% | 190.0 | 516.7 | 427.9 |

The packaged overlay opened after restore, stayed visible with the main window minimized, closed, reopened and closed again. The first automation attempt did not find the button until the accessibility tree refreshed. Manual closure interrupted longer overlay measurements, so the overlay row covers initial rendering only.

The 150 MB goal remains unmet after a fresh sync. Python accounted for 71.7 MiB after sync and 56.9 MiB on a cached launch. WebView2 used 75.7 and 74.4 MiB respectively. Twelve local recommendation calculations averaged 6.04 ms and peaked at 7.76 ms. These short samples do not establish in-game performance.

## Live companion in v0.6.0

**Auto** estimates the phase from median enemy net worth when at least three enemies have usable values. Otherwise it takes the median of at least three nonempty observed builds using their catalog costs. Mid starts at 10,000 souls and late at 25,000. These are adjustable in practice by picking Early, Mid or Late directly for unusual economies or partial scans. No match clock is inferred. The overlay follows the phase selection and shows the leading phase pick when available.

The phase options combine enemy priority, the number of covered matchups, your purchase history in the current build and a modest 12% preference for the selected category. Balanced uses a leading category of at least two owned items or a default for the selected hero. Preferences are heuristics. The standard team ranking remains available. Owned picks are excluded, direct components receive credit, and all three phases link advice to specific kit abilities for 44 heroes. The ability label describes the matchup, not a detected cast. Updated entries pending patch review are withheld. Enter available souls for local affordability. Broadcast wallets are used when available.

Review new items, upgrades and removals in the timeline. A missed item on a recognized enemy is marked **Check sale** if carried forward. Confirm a sale or misread with ×. Full inventories can displace older purchases. The first scan establishes a baseline. Use **Save snapshot** before clearing or ending a match. **Match history** shows only snapshots you choose to save and supports deletion. They include enemy heroes, purchases, your recognized build, stage, wallet, advice and the latest 60 events. They exclude screenshots, player names and account IDs.

The Tauri shell stays in Rust and the existing FastAPI app remains the only backend. WebView2 receives a low memory hint in Balanced and Performance modes and when minimized. Short CSS entrance and interaction effects stop in Performance mode, hidden windows and reduced-motion mode. No animation loop or additional framework is required. The roster reuses unchanged cards.

Validation included 48 Python tests, seven JavaScript suites and an Edge replay with 6 enemies, 21 item icons and 24 ability icons. The replay verified Wraith, early phase identification, manual mid and late selection, budget display, saved history and reduced motion. With the same synced database and six synthetic 12-item inventories, the median of 50 timed local analysis calls after five warmups fell from 18.17 ms to 4.69 ms after filtering the database queries. The full returned players, analysis and rankings matched. This measures the local analysis function only, excluding image recognition, phase planning and rendering.

### Windows measurements for v0.6.0

Deadlock was closed. CPU is the average across logical processors for 10–12 seconds. Memory is the process tree at the end of each interval, including WebView2, the Rust shell and one Python child. The last row used a separate cached launch. WebView2 can release resident pages on minimize, so readings depend on test order.

| State | CPU | Private resident MiB | Sum of working sets MiB | Private committed MiB |
| --- | ---: | ---: | ---: | ---: |
| Open after first sync | 0.106% | 160.7 | 444.2 | 331.1 |
| Minimized | 0.016% | 88.5 | 164.2 | 302.6 |
| Restored with 72 synthetic purchases | 0.039% | 140.0 | 284.2 | 359.3 |
| Ten inventory updates over ten seconds | 0.273% | 152.9 | 309.7 | 373.1 |
| Dashboard and overlay with 72 purchases, cached launch | 0.010% | 175.7 | 485.3 | 377.3 |

The open-window 150 MB goal remains unmet. Open after sync, WebView2 used 81.3 MiB, the backend 70.9 MiB and the Rust shell 8.5 MiB of private resident memory. Earlier samples before one-time cleanup were 79.9 MiB for Python after sync and 57.2 MiB with a warm catalog. The final local recommendation metric recorded 12 calls averaging 5.611 ms, maximum 7.843 ms, including initialization. A separate check confirmed Windows registered the overlay with a full roster, although the automation did not observe it in the first run after minimizing and restoring. In-game overlay behavior, GPU, FPS, live broadcast load and a baseline from the same Deadlock session remain unverified.

## Taskbar icon in v0.5.3

The dashboard and overlay now register the large Windows icon when each window opens. The v0.5.2 main window returned only its small icon. On a fresh v0.5.3 launch with a temporary database, both main-window icons matched the 32-pixel purple shield in the EXE and source artwork. The overlay uses the same code but was not visually tested. Windows can retain a cached image on an existing pin. If the old icon remains after installing and restarting, unpin Counterbuy, launch it from Start and pin the running window again.

## Automatic Deadlock data updates in v0.5.2

The packaged Windows backend reads the installed Steam build from appmanifest_1422450.acf. It shares the existing Steam notification thread to detect changes in the manifest folder and checks again at app startup, game launch and game exit. There is no timer or extra service. Deadlock must be closed for automatic downloads. If Steam cannot confirm the build or game status, use **Sync & Roadmap → Sync Live Deadlock API**. The web dashboard can use manual sync too.

The first eligible check for a new build or Counterbuy version fetches the [hero catalog](https://api.deadlock-api.com/v1/assets/heroes) and [item catalog](https://api.deadlock-api.com/v1/assets/items). Later eligible events refresh the same build after 24 hours to catch delayed data. Failed requests keep the last good SQLite catalog and wait at least 30 minutes before another automatic attempt on an eligible event. Manual sync can be triggered sooner. The public catalog can lag Steam and provides no matching Steam build guarantee.

Sync validates IDs, kit slots, prices and minimum record counts before replacing managed catalog rows in a transaction. Drafts and match history are separate. The guide compares each record against bundled fingerprints and hides affected phase picks pending review. Affected hero kits and item entries can be searched in the library. The guide flags changes relative to the bundled version, not the previous download. The dashboard shows the last sync and change counts under **Sync & Roadmap → Deadlock updates**.

The bundled scoreboard templates, artwork, recipe credits, base roster icons and editorial counter weights still require Counterbuy updates. A new item can enter the API library before the scanner recognizes its icon. Counterbuy checks for signed app updates at launch. Install them between matches.

Validation included Steam build 27678042, public data matching the 65 hero and 851 item/ability/weapon records, a Windows test manifest, deferred sync during simulated gameplay, a price change, a delisted purchase, a failed transaction and an incomplete download. All 43 Python tests and seven JavaScript suites passed. A browser replay after sync identified six enemies and 21 items. No real patch rollout, installed upgrade or fresh gameplay performance benchmark was completed.

## Ability and item guide in v0.5.1

Open **Counter Library** to search by hero, skill, purchase, class or record ID. Choose the phase link on a roster card to compare the three situational picks. Use the purchase name for the item response and × to correct the scan. The guide loads on demand, with no new service or recurring requests. It supplements the existing team ranking. Prices are base costs, and My Game marks observed owned picks. It does not infer match phase from a screenshot.

The local December 27, 2026 [heroes](https://assets.deadlock-api.com/v2/heroes) and [items](https://assets.deadlock-api.com/v2/items) snapshot includes 44 selectable heroes with 176 base abilities and 132 matchup picks. The separate record search contains 437 ability records (including shared, alternate and unused entries), 319 upgrades and 95 weapons. Of the upgrades, 173 have scanner templates and response notes, 69 are additional shop entries and 77 are unlisted. Extra shop names may be generated from internal identifiers. Raw property values are catalog data and can use internal units. A missing effect is left unconfirmed. Mode-specific entries may be unavailable in regular play.

Four missing base descriptions use short summaries for [Rake](https://deadlock.wiki/Mina), [Boot Kick](https://deadlock.wiki/Silver), [Borrowed Decree](https://deadlock.wiki/Borrowed_Decree) and [Develop Queen](https://deadlock.wiki/Solomon). Related entries are matched by hero class and may include unused skills. Recommendations are editorial suggestions, independent of observed casting or cooldown state. The original assets host failed DNS resolution. The v0.5.2 check used the working API endpoints above.

Maintainers can rebuild the offline guide with `python scripts/build_guide.py heroes.json items.json` using matching v2 exports. Review the matchup and item response text files in scripts when updating the catalog. Run `node tests/guide.test.cjs` to validate kit names, icons, prices and template coverage. SQLite updates are layered over the bundled snapshot starting with v0.5.2.

## My Game

Choose **Live Companion > Use My Game**. This stops public match discovery and spectating. This preference persists until you exit the mode. Observations stay in memory and reset on a new logged lobby or game exit. Use Clear observations between matches if logging is off. New observations use the existing local scoring engine and overlay. No account or match ID is required.

### Personalized scoreboard scans in v0.5.0

Select **My hero** before scanning to find the opposite side and read your purchases. If the scanner cannot locate your hero reliably, retake the screenshot or use **Manual side**. Manual side scans only the enemy half and clear your personal inventory from scoring. Team names follow the orange Hidden King and blue Archmother banners when both colors are clear.

Recognized purchases on your hero exclude owned counters and reduce matching direct upgrade prices. Enter available souls manually to compare the best affordable option with the highest priority priced counter. Changing this field uses the existing ranking locally. Hero-specific synergies and automatic wallet reading remain future work.

Later scans mark new enemy purchases. Remove a sold or misread purchase with **×**. A missed icon alone does not confirm a sale. Clear observations between matches. A changed enemy side, changed selected hero or three conflicting identified slots trigger a reset prompt.

The supplied Wraith screenshot passed the browser test with the manual side initially set incorrectly. The scan selected the right side, identified Archmother and all six enemy heroes including Shiv, and rendered 21 item icons and 24 ability icons. A repeat scan skipped scoring. The budget, item correction, overlay rendering, Live Draft and catalog checks passed. The browser test simulated Steam file delivery.

### Shop icons and purple interface in v0.4.13

The roster pairs purchase names with icons and shows item counts. Hover over the four ability icons for names. The same shop art appears on recommendations, the overlay, Match Analyzer, Live Draft and Counter Library. Icons for all 173 items in the recognition catalog are bundled locally. Items outside the catalog still display their names. The Windows icon, header and overlay use a violet shield.

The scanner now checks square edges and compares the top part of active items when a badge covers the bottom. In a browser replay of the supplied 1920×1080 screenshot it detected 21 purchases across six enemy columns, including Shiv's Cold Front and Holliday's Healing Rite. All 21 item icons and 24 ability icons loaded. This is a single replay. Live game accuracy and performance remain unverified. Clear observations before rescanning if a prior version added false matches.

### Respawn portraits and ability icons in v0.4.12

The scoreboard reader masks countdown digits and compares the visible parts of dimmed portraits using brightness. Low-confidence matches retain their slot. Resolved slots keep their observed purchases and return to scoreboard order. The supplied 1920×1080 image produced Baba, Viscous, Billy, Shiv, Holliday and Silver in that order. A browser replay verified that all 24 ability icons loaded and that a repeated scan skipped recalculation.

The app bundles 208 ability icons for 52 base kits from the [Deadlock API asset catalog](https://assets.deadlock-api.com/). The live roster shows base abilities. Match Analyzer pairs observed abilities with icons by name. Ability icons do not indicate cooldowns, upgrades or readiness.

### Fullscreen scoreboard scans on Windows

v0.4.11 removed the game window capture code and keyboard listener after a reported Deadlock crash. Its cause is unconfirmed. Counterbuy no longer needs a particular window mode.

1. Select your hero or choose the enemy side manually and choose **Watch Steam screenshots**. Use **Import scoreboard** to test an existing file without starting the game.
2. With the [Steam overlay](https://help.steampowered.com/en/faqs/view/3978-072C-18DF-FBF9) enabled, hold Tab until the scoreboard is visible and tap the Steam screenshot key (default F12). Steam saves an image each time. Repeat to refresh. Tab alone does nothing in Counterbuy.
3. Check the roster and counter panel. In **Manual scans, corrections & logging**, assign unclear slots starting from the clock. Clear observations between matches or when switching sides. Direct recipe components are removed when an upgrade is seen. Sales and unreadable icons may leave stale items.

While enabled, one thread waits on Windows directory notifications for the active Steam account's 760/remote/1422450/screenshots folder. It watches for parent directory creation if needed. Only new or newly modified JPEG and PNG images under 24 MB in that folder are eligible. A notified write gets up to eight 80 ms completion checks. Stop watching or exit My Game to end the watcher. Counterbuy only processes images locally. It never deletes Steam screenshots.

Each standard scoreboard has six enemy columns with twelve slots each. A worker matches icons and portraits and sends observations to the existing local counter engine. No image leaves the computer through Counterbuy. Modified layouts, effects, compression and unseen purchases limit accuracy. Unscored items remain visible.

A synthetic test matched all 72 known icons. On a supplied 1584×891 image, the app reported six enemy columns, 48 item matches and 38 item observations with threat tags. These counts are not a verified accuracy rate. Browser checks exercised import, simulated file events, repeat scans, slot assignment and stopping. A Windows filesystem test checked first-time folder creation and partial files. 37 Python tests and four JavaScript suites passed. An actual fullscreen Steam session and resource targets remain unverified.

### Manual fallback

1. Choose an enemy and Add hero, or use the local portrait scan. The kit lists base abilities from the [game catalog](https://api.deadlock-api.com/v1/assets/heroes) for 52 heroes. Ability levels, live cooldowns and hidden purchases are unknown.
2. Select the enemy. Select an inventory screenshot. No injection, process memory reads, background captures or uploaded images. The preview stays in memory until applied, discarded or replaced.
3. Drag around the visible item grid, including empty slots. Set rows and columns to match. The previous box is reused for equal-sized images in the session. Confirm the enemy and item names before replacing their inventory. A partial scan replaces the prior set for that enemy.
4. Unrecognized items are skipped. Correct errors by unchecking items or scanning again. 173 templates use downsampled Valve shop images from the [Deadlock API](https://api.deadlock-api.com/v1/assets/items). The engine prefers curated item tags. For some otherwise unscored purchases, local mode uses heuristic threat weights from catalog stats like fire rate, power and slow. It cannot determine unseen purchases or model every Street Brawl offer.
5. **Optional Buy Plan support** reads new lineup summaries from [Buy Plan](https://gamebanana.com/mods/738073) when installed separately and logging is enabled. Use Launch Deadlock with logging before joining. Counterbuy does not install or modify that mod. It may alter quick-buy and conflict with other HUD layouts. Diagnostic formats may change. Enemy purchases are not present in those summaries.

Testing used six [public inventory examples](https://github.com/Dakraid/deadlock-blueprint-linux/tree/main/tests/vision). One matched all ten occupied slots and produced eight ranked recommendations for a manually selected hero. Others had missing matches and a false positive. The frames depict visible inventory grids, not a verified enemy inspection layout. Headless browser testing verified import, scoring, clearing and exiting. Tests used simulated Buy Plan lines. Native in-game capture, real mod output and performance remain unverified.

## Local portrait scan without a broadcast

Open Live Companion and expand **Scan enemy heroes locally**. Choose the enemy side. Import a full game screenshot. Check suggestions, remove errors and choose **Use checked heroes in Live Draft**. This replaces draft heroes and clears old items. Add missing heroes and enemy items manually. Enable **Show draft on overlay** to show those results in the compact window. Uncheck it to return to live recommendations.

Only the local hero catalog and the existing recommendation engine are used for scoring. Live Draft skips unprofiled heroes. My Game can still associate their items. No live stats, purchases or player identities are inferred. The existing shop recommendations do not model Street Brawl's round-specific offers.

The matcher uses small templates derived from Valve hero artwork via the [Deadlock API](https://api.deadlock-api.com/v1/assets/heroes). On 15 [public development frames](https://github.com/Dakraid/deadlock-blueprint-linux/tree/main/tests/vision) used during tuning, it proposed 36 of 59 labeled enemy portraits, all matching the labels after normalizing hero names. Frames overlap. This is not an independent accuracy estimate. One imported fixture passed the browser check through draft scoring, including four profiled heroes and one unsupported hero. Actual Windows game capture, skins, Street Brawl and custom games remain unverified.

## Local match ID detection

Before joining a new game, choose Use Steam account, enable Auto-detect and Save. With Deadlock closed, use Launch Deadlock with logging. This requests a Steam launch with -condebug for this session. Alternatively add -condebug to Deadlock's Steam launch options for future sessions. Steam may ask you to confirm launch arguments. The game writes console.log to disk. It can grow and contain private information. Do not share the raw log.

The Windows watcher listens for changes in the game directory using one waiting thread during automatic discovery. It ignores existing lines and reads only newly appended data. It looks for a [reported lobby creation line](https://github.com/deadlock-mod-manager/deadlock-mod-manager/issues/580), extracts a numeric match ID and passes it to normal tracking. Raw lines are neither stored by Counterbuy nor transmitted. The match ID goes to the Deadlock API. Stop disables discovery. A manual connection suspends it.

Verified the installed paths and the Windows notification path using a temporary log and simulated broadcast. A real launch and match announcement in each mode remain unverified. This cannot restore a past match, start a missing broadcast, guarantee the current log format or bypass service limits.

## Watch search and live request limits

Track Match saves the Auto-detect checkbox. When enabled, the Watch search pauses for a manual connection and resumes after it ends or fails. Stop disables both. The companion displays the latest successful Watch check. A public index sample contained 57 Street Brawl games, but the test account and specific match were absent at the time of inspection.

On HTTP 429, Counterbuy observes Retry-After or applies a 60-second local cooldown when no reset is known. The service may enforce longer limits. The cooldown is in memory. An exact Watch roster, when available, is labeled as a snapshot. The app does not repeatedly spectate the same failed ID. Use Track Match to retry it after the limit expires.

## Custom matches

If you know the match ID, enter it directly. Track Match now saves a supplied account ID even if you did not click Save first. If you only know the numeric party ID, expand Custom game and choose Find match. This uses the Deadlock API custom party lookup on demand. It does not join the lobby. Confirm the returned match ID before tracking.

A second solo custom game was listed in the broadcast directory but missing from the Watch index. Querying the existing broadcast returned an HTTP 200 event stream followed by a 502 relay error. No controller data arrived. You can now open Live Draft while waiting. The party lookup was tested with simulated responses. It cannot make the relay publish data.

## Overlay, automatic tracking and recording

The overlay opens asynchronously and stays hidden until the page loads. An isolated Windows WebView2 test confirmed a visible window, dark background and two header buttons. In-game compositing and click-through still need validation.

On Windows select Use Steam account to read the current account number locally. Review it and choose Save. The public match search uses that account ID. When found, the app tracks the match and fills the ID field unless you are editing it. A simulated one-player match verified selection and player naming. The public index can omit custom games.

Record stats captures observed changes from a connected broadcast. Stop recording and Export JSONL before closing. Records contain a match ID, observation times, numbered player slots, team, hero, stats, available ultimate fields and items. They exclude player names and Steam account IDs. The log stays in memory until exported and stops on disconnect, match change or 8 MiB of encoded data. It cannot recover missed events, hidden players or a missing stream. The app does not record video. Export formatting and the size cap passed JS tests. The installed download dialog remains unverified.

## When a custom game shows a spectator but no players

The service can obtain a spectator slot before Valve publishes any data. A real custom game appeared in the broadcast directory but returned HTTP 502 after the relay failed to start. It had no roster in the separate Watch index. Saving an account ID identifies your player once data arrives. It cannot start the relay.

For this relay error, Counterbuy checks the public Watch index once with a five-second timeout. When the exact match is listed, it shows a static roster with available names and heroes. It does not claim a live connection or estimate stats or purchases. If no roster is available, open Live Draft and enter enemy heroes and items manually. There are no automated spectator retries. Stop clears the snapshot.

## Game and account detection

Steam reports whether Deadlock is running. Counterbuy listens to Windows registry notifications for the Steam app's Running flag. One waiting thread starts and stops with the backend. No process memory, screen capture or game injection is used. This reflects Steam's state, which may lag the game. If the flag is unavailable, discovery continues normally.

Save your numeric account ID and enable Auto-detect. While searching, the app checks the public Watch index every 20 seconds. It pauses searches when Steam reports Deadlock closed. Manual tracking stays available. The broadcast badge confirms live player data. Only a matching account in the current live roster confirms participation.

For a custom game, enter the live match ID in Live Match Companion and choose Track Match. The [Deadlock API](https://api.deadlock-api.com/openapi.json) must be able to spectate the lobby. Automatic discovery sees only the top 200 Watch matches. A successful live custom-lobby stream remains unverified.

## Roster and history from v0.4.1

The roster uses a local catalog before the first sync and on cached matches. Vindicta’s repeated ability upgrades now appear once per ability, separate from purchased gear. The app uses broadcast names when available and requests missing public names in batches from Deadlock API using account IDs. Missing names display as “Name unavailable”. The in-memory cache lasts one hour for successful lookups and one minute for missing profiles. Hero artwork belongs to Valve and is sourced via [Deadlock API](https://api.deadlock-api.com/v1/assets/heroes). The project license does not cover game artwork. The bundle includes 62 portraits with initials as fallback.

Load up to 20 recent matches for the saved account on demand. The optional overlay remembers placement and supports click-through and Ctrl+Shift+O while the companion has focus.

## Live advice

Save your Steam account number and preferred build in Live Companion. Once matched to the roster, your active upgrades are excluded from the suggested counters. Next purchase shows the highest-ranked option within your wallet and the shortfall for the first choice. Live advice credits known direct components when the recipe price matches the catalog. Nested recipes remain unverified. Your wallet can update without recalculating the full score.

Enemy priority sums the existing engine's threat signals for each enemy and names their strongest category. It does not predict duel outcomes. The draft and library catalog now loads on first use. Closing the overlay destroys its WebView. Performance mode and minimized windows request a lower WebView2 memory target.

## Verified

| Area | Evidence |
| --- | --- |
| Broadcast to WebSocket | In the v0.3.3 check, the app connected by ID to a public broadcast, returned two teams of six with 12 distinct heroes, and excluded two spectators. All players had KDA, net worth, hero damage and healing fields. |
| Items and counters | In the v0.3.3 check, the tracked roster changed from 98 to 99 upgrades. The engine returned eight ranked recommendations. Sample IDs matched the public shop catalog. This does not establish that every patch or every upgrade has a curated counter. |
| Public match 161193450 | Fresh and cached analysis returned 12 player names, 12 distinct heroes, 12 accessible portraits and zero unknown items. Recent history returned 20 matches. Mock tests also covered profile service failure, repeated abilities and direct component pricing. |
| Update package | The x64 setup built successfully. Its installer signature and signed version verified with the v0.3.2 public key. |
| Regression checks | 36 Python tests passed, including simulated launch, exit, manual tracking and roster confirmation, covering existing engine rules, web API, drafts, caching, Git updates, live inventory decoding, spectator filtering, partial updates, roster changes, timeline clearing results on stop, ranking, inventory exclusion and wallet updates. Three JavaScript files passed syntax checks. |

## Implemented with limited validation

- Live Companion opens first on desktop. Select the opposing team manually or save a numeric Steam account ID. Automatic discovery only sees public indexed matches. A second broadcast returned relay waiting messages. Match ID cannot force a private or unavailable broadcast to stream.
- Health, level, available souls, net worth and ultimate training use controller fields. The timeline records changes observed after connection. Removal can mean a sale or an upgrade. Timestamps describe local observations, not exact game time.
- WebSocket connections receive an initial snapshot and then changed players and sections. Delivery batches changes over 150 ms. Scoring follows hero, inventory and existing kill and healing thresholds. The overlay ignores roster-only updates. Performance, Balanced and Detailed modes show 5, 15 and 60 recent changes.
- The desktop app checks for signed updates at launch and on request. An installed upgrade to v0.5.2 and relaunch remains unverified. In v0.4.0 two initial launches exited before sampling for an unknown reason. The measured run and three consecutive repeat checks opened the dashboard, returned a healthy backend version and closed the backend on exit.

## Performance and next work

### v0.5.0 idle measurements

On this Windows PC with Deadlock closed, the release EXE used one bundled backend and six WebView2 processes. Each sample used 12 seconds of process CPU time normalized across all logical processors and an end-of-interval memory reading. The dashboard was in My Game, with no scan running and no overlay. A zero CPU reading means the counter registered no increase during that interval.

| Dashboard | CPU | Private resident MiB | Summed working sets MiB | Private committed MiB |
| --- | ---: | ---: | ---: | ---: |
| Open | 0.000% | 147.9 | 453.1 | 290.8 |
| Minimized | 0.024% | 149.4 | 465.1 | 290.6 |

Private resident memory excludes shared pages. It reached 155.1 MB open and 156.7 MB minimized, above the 150 MB goal. WebView2 accounted for 83.5 and 84.9 MiB respectively, with 57.1 MiB for Python and 7.4 MiB for the shell. Minimizing did not measurably reduce resident memory. The previously running v0.4.13 instance used 168.6 MiB and 0.54% CPU, but its uptime and prior activity differed. This comparison cannot establish a sustained improvement.

The idle CPU samples were below 1%. GPU, FPS, overlay, repeated scans, live matches and full scoring need a same-session game baseline. The app caches portrait features and item brightness in the scan worker. Identical accepted observations skip scoring, and the wallet control makes no backend requests.

### Earlier measurements

Matched standalone runs used the same isolated SQLite database and ten-second CPU intervals on this PC. Memory values are end samples across the process tree. Shared pages can count more than once in summed working sets. Private bytes are committed private memory, not resident RAM.

| Build and state | Normalized CPU | Private MiB | Summed working sets MiB |
| --- | ---: | ---: | ---: |
| 0.3.3 open | 0.010% | 299.7 | 457.7 |
| 0.4.0 open | 0.039% | 267.8 | 478.9 |
| 0.3.3 minimized | 0.010% | 300.1 | 485.3 |
| 0.4.0 minimized | 0.039% | 269.0 | 489.1 |

Private bytes fell but combined working sets rose. CPU was below 1% in both short samples. The 150 MB goal remains unmet. The game was closed so these figures cannot establish gaming impact. WebView2 remains the largest contributor. The live server returned HTTP 429 at capacity during the v0.4.0 check. After the capacity error, a retry on a public broadcast returned 12 players and 139 items. With one roster member selected in an isolated profile, 12 owned upgrades were excluded, 5 enemies with scored signals ranked, and Counterspell appeared as an affordable option among 8 recommendations. Simulated wallet changes also passed.

1. Measure the new build with the same running Deadlock session, including baseline, open, minimized, overlay, live collection and full scoring. Compare private working sets, GPU, frame times, CPU and event latency. Investigate WebView2 memory and idle overlay lifetime first.
2. Validate automatic account discovery, reconnect behavior, item sales, upgrades and ultimate timing across more matches. Readiness is deliberately unknown without a confirmed clock.
3. Add hero-specific recommendations and test multi-step recipes across patches. Expand post-match analysis.
4. Verify overlay controls during gameplay. Check placement across different monitors and DPI settings, click-through and shortcut behavior.

The desktop source remains on the feature branch pending a pull request to protected main.
