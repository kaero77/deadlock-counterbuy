# Deadlock Counterbuy | Windows v0.4.10 | Made by Kayvee

[Release and installer](https://github.com/kaero77/deadlock-counterbuy/releases/tag/v0.4.10) · [Source](https://github.com/kaero77/deadlock-counterbuy/tree/codex/tauri-desktop-foundation)

If you have v0.3.2 or newer, open Sync & Roadmap, choose Check for Updates and then Install Update & Restart between matches. Earlier versions need the setup executable once. The release signature verifies the updater download. It is separate from Windows publisher signing.

## My Game

Choose **Live Companion > Use My Game**. This stops public match discovery and spectating. This preference persists until you exit the mode. Observations stay in memory and reset on a new logged lobby or game exit. Use Clear observations between matches if logging is off. New observations use the existing local scoring engine and overlay. No account or match ID is required.

### Automatic Tab scans on Windows

Choose the enemy side and **Enable Tab scans** once per session. Hold Tab in the foreground Deadlock window for about one second. Release and hold again to refresh. The main window and optional overlay show the result. The standard two-column by six-row item grid is assumed. Use a borderless window if Windows returns black frames. Modified HUDs, effects, resolution, aspect ratio and game updates can affect accuracy.

While enabled, a Windows message thread wakes on keyboard input. It checks Tab and shortcut modifier state without retrieving typed characters. One timer waits 350 ms for the scoreboard. The app checks focus and the executable path, reads one upper client region into memory, and passes it to a worker for local comparison. Only item keys, slot numbers and hero IDs reach the local scoring engine. Stop Tab scans or exit My Game to stop the listener. The option starts off. No game memory reads, input blocking, frame uploads or continuous video.

The scanner merges purchases. It cannot reliably detect sales or upgrades. Clear observations between matches and when changing sides. Under **Manual scans, corrections & logging**, replace an inventory or assign an identified hero to an unknown slot. Slots count outwards from the clock. A later confident match can resolve a previously unnamed slot. Review results before buying.

A local browser test with a supplied 1584×891 Tab image and simulated desktop events found six enemy columns, four named heroes and 47 candidate item matches. Two obscured portraits remained unassigned. This is a detection count, not a verified accuracy rate. The test covered a repeated scan, slot assignment and stopping. Live Windows key handling and graphics capture still require a game test. Automated checks passed across 36 Python tests and four JavaScript suites.

### Manual fallback

1. Choose an enemy and Add hero, or use the local portrait scan. The kit lists base abilities from the [game catalog](https://api.deadlock-api.com/v1/assets/heroes) for 52 heroes. Ability levels, live cooldowns and hidden purchases are unknown.
2. Select the enemy. Click **Scan items in 5s**, focus Deadlock and make that enemy's items visible. Alternatively choose an inventory screenshot. The Windows scan verifies the foreground title and executable path and reads one client frame. No injection, process memory reads, background captures or uploaded images. The preview stays in memory until applied, discarded or replaced.
3. Drag around the visible item grid, including empty slots. Set rows and columns to match. The previous box is reused for equal-sized images in the session. Confirm the enemy and item names before replacing their inventory. A partial scan replaces the prior set for that enemy.
4. Unrecognized items are skipped. Correct errors by unchecking items or scanning again. 173 templates use downsampled Valve shop images from the [Deadlock API](https://api.deadlock-api.com/v1/assets/items). The engine prefers curated item tags. For some otherwise unscored purchases, local mode uses heuristic threat weights from catalog stats like fire rate, power and slow. It cannot determine unseen purchases or model every Street Brawl offer.
5. **Optional Buy Plan support** reads new lineup summaries from [Buy Plan](https://gamebanana.com/mods/738073) when installed separately and logging is enabled. Use Launch Deadlock with logging before joining. Counterbuy does not install or modify that mod. It may alter quick-buy and conflict with other HUD layouts. Diagnostic formats may change. Enemy purchases are not present in those summaries.

Testing used six [public inventory examples](https://github.com/Dakraid/deadlock-blueprint-linux/tree/main/tests/vision). One matched all ten occupied slots and produced eight ranked recommendations for a manually selected hero. Others had missing matches and a false positive. The frames depict visible inventory grids, not a verified enemy inspection layout. Headless browser testing verified import, scoring, clearing and exiting. Tests used simulated Buy Plan lines. Native in-game capture, real mod output and performance remain unverified.

## Local portrait scan without a broadcast

Open Live Companion and expand **Scan enemy heroes locally**. Choose the enemy side. On Windows, choose **Scan once in 5s** and focus the Deadlock window with the portrait bar visible. Alternatively import a full game screenshot. Check suggestions, remove errors and choose **Use checked heroes in Live Draft**. This replaces draft heroes and clears old items. Add missing heroes and enemy items manually. Enable **Show draft on overlay** to show those results in the compact window. Uncheck it to return to live recommendations.

The optional one-shot Windows reader checks that the foreground window is titled Deadlock. It reads a small top strip of the client area. The app does not save or send the image. There is no continuous scan, game memory access, injection or extra service. A blocked or blank capture can occur with some graphics modes. A screenshot file can be used instead. Only the local hero catalog and the existing recommendation engine are used for scoring. Live Draft skips unprofiled heroes. My Game can still associate their items. No live stats, purchases or player identities are inferred. The existing shop recommendations do not model Street Brawl's round-specific offers.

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
- The desktop app checks for signed updates at launch and on request. An installed upgrade to v0.4.10 and relaunch remains unverified. In v0.4.0 two initial launches exited before sampling for an unknown reason. The measured run and three consecutive repeat checks opened the dashboard, returned a healthy backend version and closed the backend on exit.

## Performance and next work

No v0.4.10 performance claim is made. Matched standalone runs used the same isolated SQLite database and ten-second CPU intervals on this PC. Memory values are end samples across the process tree. Shared pages can count more than once in summed working sets. Private bytes are committed private memory, not resident RAM.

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
