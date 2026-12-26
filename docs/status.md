# Deadlock Counterbuy | Windows v0.3.3

[Release and installer](https://github.com/kaero77/deadlock-counterbuy/releases/tag/v0.3.3) · [Source](https://github.com/kaero77/deadlock-counterbuy/tree/codex/tauri-desktop-foundation)

If you have v0.3.2, open Sync & Roadmap, choose Check for Updates and then Install Update & Restart between matches. Earlier versions need the setup executable once. The release signature verifies the updater download. It is separate from Windows publisher signing.

## Verified

| Area | Evidence |
| --- | --- |
| Broadcast to WebSocket | The app connected by ID to a public broadcast, returned two teams of six with 12 distinct heroes, and excluded two spectators. All players had KDA, net worth, hero damage and healing fields. |
| Items and counters | The tracked roster changed from 98 to 99 upgrades. The engine returned eight ranked recommendations. Sample IDs matched the public shop catalog. This does not establish that every patch or every upgrade has a curated counter. |
| Update package | The x64 setup built successfully. Its installer signature and signed version verified with the v0.3.2 public key. |
| Regression checks | 18 tests passed, covering existing engine rules, web API, drafts, caching, Git updates, live inventory decoding, spectator filtering, partial updates, roster changes, timeline and clearing results on stop. Three JavaScript files passed syntax checks. |

## Implemented with limited validation

- Live Companion opens first on desktop. Select the opposing team manually or save a numeric Steam account ID. Automatic discovery only sees public indexed matches. A second broadcast returned relay waiting messages. Match ID cannot force a private or unavailable broadcast to stream.
- Health, level, available souls, net worth and ultimate training use controller fields. The timeline records changes observed after connection. Removal can mean a sale or an upgrade. Timestamps describe local observations, not exact game time.
- WebSocket connections receive an initial snapshot and then changed players and sections. Delivery batches changes over 150 ms. Scoring follows hero, inventory and existing kill and healing thresholds. The overlay ignores roster-only updates. Performance, Balanced and Detailed modes show 5, 15 and 60 recent changes.
- The desktop app checks for signed updates at launch and on request. A complete installed v0.3.2 to v0.3.3 upgrade and relaunch remains unverified. The existing installation was left open.

## Performance and next work

An eight-second sample of the existing v0.3.2 installation while waiting for a match showed 0.012% normalized CPU, 528.3 MiB of summed working sets and 272.4 MiB of private bytes. Six WebView2 processes accounted for about 407 MiB of summed working sets. Shared pages can be counted more than once. Private bytes measure committed private memory, not resident RAM. This sample exceeds the 150 MB goal and does not establish performance for v0.3.3.

1. Measure the new build with the same running Deadlock session, including baseline, open, minimized, overlay, live collection and full scoring. Compare private working sets, GPU, frame times, CPU and event latency. Investigate WebView2 memory and idle overlay lifetime first.
2. Validate automatic account discovery, reconnect behavior, item sales, upgrades and ultimate timing across more matches. Readiness is deliberately unknown without a confirmed clock.
3. Complete owned-item and hero-specific recommendations, match history and post-match analysis.
4. Verify overlay controls during gameplay. Add saved window placement, shortcuts, click-through and local image caching.

The desktop source remains on the feature branch pending a pull request to protected main.
