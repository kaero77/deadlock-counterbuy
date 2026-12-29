# Performance plan and acceptance record

Performance is a release requirement. No target in this document is marked as achieved until a Windows build is measured during the same Deadlock session used for the baseline.

## Acceptance targets

- Idle RAM target: below 150 MB.
- Average idle CPU target: below 1%.
- GPU target: approximately zero when idle; report the measurement tool and sampling interval.
- Event-driven updates wherever the chosen source supports them. No aggressive polling.
- One local backend process: FastAPI. No additional local live-data process without explicit approval.
- Minimized windows skip DOM rendering while continuing to receive and retain the latest live snapshot.
- Only changed match state is sent, and recommendations are recalculated only when their inputs change.
- No default game-process injection, memory reading, OCR, or screen capture.

## Modes

- **Performance:** minimal visible refresh work and no decorative motion; preserve event collection and recommendation correctness.
- **Balanced:** normal full companion view and live updates.
- **Detailed:** additional timeline/history/statistical analysis, preferably used outside active gameplay.

Mode-specific analysis must not discard source events or silently reduce recommendation accuracy. The saved mode currently throttles visible dashboard rendering to 1 Hz in Performance, 4 Hz in Balanced, or 10 Hz in Detailed. The backend continues ingesting all events and only recomputes recommendations when the relevant threat signature changes. Timeline display limits are 5, 15 and 60 observed changes respectively.

## Measurement protocol

Use the same machine, graphics settings, map/session conditions, and Deadlock process for each paired run. Capture a baseline with Deadlock running and Counterbuy closed, then repeat with Counterbuy in each of these states:

1. Desktop window open and idle.
2. Desktop window minimized.
3. Overlay active.
4. Live tracking active.
5. Full match tracking and recommendation processing active.

Record each Counterbuy process separately (Tauri/WebView and FastAPI): working set and private bytes, average CPU over a fixed interval, GPU engine utilization where Windows exposes it, backend event processing time, WebSocket messages per second, recommendation calculation duration, and source-event-to-UI latency. The on-demand `/api/performance` endpoint now reports FastAPI working set, sampled CPU, event processing, recommendation duration, and WebSocket sends; Windows GPU use and whole-app process totals still need the external benchmark. Record the tool, interval, app build, match/session, and run date with every result. Investigate material regressions before release.

## Current implementation status

The desktop UI does not run a rendering loop. Its live WebSocket handler skips dashboard rendering while the window is hidden and renders the latest snapshot on restore. Visible render rates follow the selected mode; live event ingestion continues. The overlay is a separate small Tauri window and reconnects only after a dropped socket. See status.md for observations. The delivery task waits for a change, then batches updates over 150 ms. It stops with the broadcast. The single SSE connection times out after 90 seconds without data.
