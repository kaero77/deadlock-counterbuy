/* Overwolf GEP listener and local FastAPI bridge. No in-game window is created. */
(() => {
  const BACKEND_SOCKET = "ws://127.0.0.1:8000/ws/overwolf";
  const state = { game_info: {}, match_info: {} };
  let socket = null;
  let retryTimer = null;
  let retryDelayMs = 1000;
  let publishTimer = null;
  let bridgeStatus = "starting";

  const parseValue = (value) => {
    if (typeof value !== "string") return value;
    try { return JSON.parse(value); } catch { return value; }
  };

  function send(type, extra = {}) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type, ...extra }));
    }
  }

  function scheduleSnapshot() {
    if (publishTimer) clearTimeout(publishTimer);
    publishTimer = setTimeout(() => {
      publishTimer = null;
      send("snapshot", { snapshot: { info: state } });
    }, 75);
  }

  function mergeInfoUpdate(update) {
    let info = parseValue(update && update.info);
    if (!info || typeof info !== "object") info = update;
    if (!info || typeof info !== "object") return;

    const nextMatchId = info.match_info && parseValue(info.match_info.match_id);
    const currentMatchId = state.match_info && parseValue(state.match_info.match_id);
    if (nextMatchId && currentMatchId && String(nextMatchId) !== String(currentMatchId)) {
      state.match_info = {};
    }
    if (info.category && info.key) {
      const category = String(info.category);
      if (category === "match_info" && String(info.key) === "match_id") {
        const nextId = parseValue(info.data ?? info.value);
        const currentId = parseValue(state.match_info.match_id);
        if (nextId && currentId && String(nextId) !== String(currentId)) state.match_info = {};
      }
      state[category] = state[category] || {};
      state[category][String(info.key)] = parseValue(info.data ?? info.value);
    } else {
      for (const [feature, values] of Object.entries(info)) {
        if (!values || typeof values !== "object" || Array.isArray(values)) continue;
        state[feature] = { ...(state[feature] || {}), ...values };
      }
    }
    scheduleSnapshot();
  }

  function connectBackend() {
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return;
    try {
      socket = new WebSocket(BACKEND_SOCKET);
      socket.onopen = () => {
        retryDelayMs = 1000;
        bridgeStatus = "bridge_connected";
        send("status", { status: bridgeStatus });
        scheduleSnapshot();
      };
      socket.onclose = () => {
        bridgeStatus = "backend_disconnected";
        retryTimer = setTimeout(connectBackend, retryDelayMs);
        retryDelayMs = Math.min(retryDelayMs * 2, 15000);
      };
      socket.onerror = () => { bridgeStatus = "backend_error"; };
    } catch (error) {
      bridgeStatus = "backend_error";
      retryTimer = setTimeout(connectBackend, retryDelayMs);
      retryDelayMs = Math.min(retryDelayMs * 2, 15000);
    }
  }

  function showDesktop() {
    if (!window.overwolf || !overwolf.windows) return;
    overwolf.windows.obtainDeclaredWindow("desktop", (result) => {
      const windowId = result && (result.window && result.window.id || result.window_id);
      if (windowId !== undefined) overwolf.windows.restore(windowId, () => {});
    });
  }

  function initializeGep() {
    connectBackend();
    if (!window.overwolf || !overwolf.games || !overwolf.games.events) {
      bridgeStatus = "overwolf_api_unavailable";
      return;
    }

    overwolf.games.events.onInfoUpdates2.removeListener(mergeInfoUpdate);
    overwolf.games.events.onInfoUpdates2.addListener(mergeInfoUpdate);
    overwolf.games.events.onError.addListener((error) => {
      bridgeStatus = "gep_error";
      send("status", { status: bridgeStatus, error: error && error.reason || "GEP error" });
    });
    overwolf.games.events.onNewEvents.addListener((eventBatch) => {
      const events = eventBatch && eventBatch.events || [];
      if (events.length) {
        state.match_info = { ...(state.match_info || {}), recent_events: events };
        scheduleSnapshot();
      }
    });

    overwolf.games.events.setRequiredFeatures(["game_info", "match_info"], (result) => {
      if (!result || result.success !== true) {
        bridgeStatus = "gep_unavailable";
        send("status", { status: bridgeStatus, error: result && result.error || "Could not register Deadlock GEP features" });
        return;
      }
      bridgeStatus = "gep_ready";
      send("status", { status: bridgeStatus });
      overwolf.games.events.getInfo((current) => {
        if (current && current.success && current.res) mergeInfoUpdate({ info: current.res });
      });
    });

    if (overwolf.games.onGameLaunched && overwolf.games.onGameLaunched.addListener) {
      overwolf.games.onGameLaunched.addListener(showDesktop);
    }
    if (overwolf.games.onGameInfoUpdated && overwolf.games.onGameInfoUpdated.addListener) {
      overwolf.games.onGameInfoUpdated.addListener((info) => {
        const game = info && info.gameInfo;
        if (game && String(game.classId) === "24482") showDesktop();
      });
    }
    if (overwolf.games.getRunningGameInfo) {
      overwolf.games.getRunningGameInfo((result) => {
        if (result && result.success && result.gameInfo && String(result.gameInfo.classId) === "24482") showDesktop();
      });
    }

    if (overwolf.settings && overwolf.settings.hotkeys && overwolf.settings.hotkeys.onPressed) {
      overwolf.settings.hotkeys.onPressed.addListener((event) => {
        if (event && event.name === "counterbuy_show_desktop") showDesktop();
      });
    }
  }

  initializeGep();
})();
