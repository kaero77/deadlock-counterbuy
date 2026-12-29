/* Deadlock Counterbuy — Frontend Application (Zero Node.js / Zero Build Step) */

const state = {
  health: null,
  heroes: [],
  items: [],
  threatLabels: {},
  currentMatchId: null,
  draftHeroes: new Set(),
  draftItems: new Set(),
  toastTimer: null,
  liveSocket: null,
  liveReconnectTimer: null,
  liveReconnectDelay: 1000,
  performanceMode: "balanced",
  liveRenderTimer: null,
  lastLiveRenderAt: 0,
};

// The browser dashboard remains same-origin. Tauri uses the single local
// FastAPI process on the existing development port.
const DESKTOP_MODE = Boolean(window.__TAURI_INTERNALS__);
let API_ORIGIN = "";
let latestLiveSnapshot = null;

const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function portrait(id, name) {
  const label = esc(String(name || "?").slice(0, 1));
  const valid = Number.isInteger(id) && id > 0 && ![56, 57, 82].includes(id);
  return `<span class="portrait" aria-hidden="true">${label}${valid ? `<img src="portraits/${id}.webp" alt="" loading="lazy">` : ""}</span>`;
}
function renderBudget(snapshot) {
  if(snapshot?.connection_status!=="local_game") return;
  const {goal,now,primary,save,detail,needsSlot}=purchasePlan(snapshot,chosenPhase || snapshot.stage,liveWallet(snapshot));
  const count=snapshot.local_context?.owned?.length;
  const summary=[];
  if(count===12) summary.push("Inventory full · upgrades prioritised.");
  if(save && now) summary.push("Alternatively, save "+formatSouls(save)+" for "+goal.name+".");
  if(!Number.isFinite(liveWallet(snapshot))) summary.push("Enter available souls to see what you can buy.");
  $("budgetAdvice").textContent=summary.join(" ");
  const title=needsSlot?"Free a slot for":now?"Buy now":save?"Save "+formatSouls(save)+" for":"Target";
  const text=primary ? title+" · "+primary.name+" ("+formatSouls(primary.cost)+")"+(detail?" · vs "+detail:"") :
    "Add enemy observations for counter advice.";
  if($("liveBuy").textContent!==text) $("liveBuy").textContent=text;
}
function purchases(items, player=null, missing=[], uncertain=[]) {
  if (!items?.length) return "";
  const cells=items.map(item=>{
    const review=player && uncertain.includes(item.class_name)
      ? `<button type="button" class="review-item" data-hero="${player.hero_id}" data-review="${esc(item.class_name)}" aria-label="Review ${esc(item.name)}">Review</button>` : "";
    const fresh=player?.new_items?.includes(item.class_name);
    const check=missing.includes(item.class_name);
    const remove=player ? `<button type="button" data-hero="${player.hero_id}" data-remove-item="${esc(item.class_name)}" aria-label="Remove ${esc(item.name)}" title="Remove sold or incorrect item">×</button>` : "";
    return `<li data-tier="${Number(item.tier)||0}" title="${Number(item.cost)||"Unknown"} souls">${shopIcon(item)}<span>${item.class_name ? `<button type="button" class="item-guide" data-lookup="${esc(item.class_name)}">${esc(item.name || "Unknown item")}</button>` : esc(item.name || "Unknown item")}${review || (check ? '<em class="check-item" title="Use × to remove now. One missing item needs three clear scans with two stable purchases. Two missing items need four scans with three stable purchases.">Check sale</em>' : fresh ? '<em class="new-item">New</em>' : "")}</span>${remove}</li>`;
  });
  return `<ul class="purchases" aria-label="Purchased items">${cells.join("")}</ul>`;
}

let baseKits = {};
function abilityRow(player, observedOnly=false) {
  const id=player.hero_id;
  const kit=Number.isInteger(id) ? baseKits[id] || [] : [];
  const names=observedOnly ? player.abilities : (kit.length ? kit : player.abilities);
  if(!names?.length) return "";
  const entries=names.map(name=>{
    const slot=kit.indexOf(name);
    const icon=slot<0 ? "" : `<img src="abilities/${id}-${slot}.webp" width="24" height="24" alt="" loading="lazy">`;
    return `<span tabindex="0" data-kit="${id}" data-slot="${slot}" class="kit-ability${icon ? "" : " no-icon"}" title="${esc(name)}" aria-label="${esc(name)}">${icon}<span>${esc(name)}</span></span>`;
  });
  return `<div class="kit-abilities" role="group" aria-label="${observedOnly?"Observed abilities":"Base abilities"}">${entries.join("")}</div>`;
}
document.addEventListener("error", event => {
  if (event.target.matches?.(".kit-ability img")) {
    event.target.parentElement.classList.add("no-icon");
    event.target.remove();
  }
  if (event.target.matches?.(".portrait img")) event.target.remove();
}, true);

function formatSouls(val) {
  if (typeof val !== "number" || Number.isNaN(val)) return "—";
  return `${val.toLocaleString()} Souls`;
}

function formatDuration(sec) {
  if (typeof sec !== "number" || sec <= 0) return "Unknown";
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function formatStat(value) {
  if (value === null || value === undefined || value === "") return "—";
  return Number(value || 0).toLocaleString();
}

let renderedAnalysis, renderedTimeline, renderedPlayers, rosterKey;
let statLog = null;
let recording = false;

function updateRecording(snapshot, players) {
  const live = snapshot?.connection_status === "in_match" && snapshot.connected && !snapshot.stale;
  if (recording) {
    let message = "";
    if (!live || statLog.matchId !== snapshot.match_id) message = "Feed changed or ended.";
    else if (players && !statLog.append(players)) message = "8 MiB limit reached.";
    if (message) stopRecording(message);
  }
  const disabled = !recording && !live;
  if ($("recordLive").disabled !== disabled) $("recordLive").disabled = disabled;
}

function stopRecording(reason) {
  recording = false;
  $("recordLive").textContent = "Record stats";
  $("exportLive").disabled = !statLog.lines.length;
  $("recordNote").textContent = reason + " " + statLog.lines.length + " updates. Export before closing.";
}

function paintRoster(players,local,rosterOnly,failed,snapshot,previous) {
  if (!players.length) {
    $("liveRoster").innerHTML = `<div class="empty-card">${local ? "Waiting for your local lineup or an inventory scan." : failed ? "No live player data. Use Live Draft to enter enemy heroes and items manually." : "Waiting for broadcast player data."}</div>`;
  } else {
    const card = player => {
      const teamClass = local && snapshot.local_context?.team==null ? "unknown" : player.team === 0 ? "amber" : player.team === 1 ? "sapphire" : "unknown";
      const observedItems = player.active_items || [];
      const missing = local ? snapshot.missing?.[player.hero_id] || [] : [];
      const current = observedItems.filter(item=>!missing.includes(item.class_name));
      const items = purchases(current,local ? player : null,[],snapshot.uncertain?.[player.hero_id]);
      const pending = purchases(observedItems.filter(item=>missing.includes(item.class_name)),player,missing);
      const ult = player.ultimate_ready === true
        ? "Ready"
        : player.ultimate_trained === true
          ? "Trained"
          : player.ultimate_trained === false
            ? "Not trained"
            : "Unknown";
      const localTag = player.team === snapshot.enemy_team ? `<span class="live-local-tag">ENEMY</span>` : player.is_local ? `<span class="live-local-tag">YOU</span>` : "";
      return `<article class="live-player-card ${teamClass}">
        <div class="live-player-head">
          ${portrait(player.hero_id, player.hero_name)}<div class="roster-identity"><div class="live-hero-name">${esc(player.hero_name || "Unknown hero")}</div><div class="live-player-name">${esc(player.player_name || "Name unavailable")} ${localTag}</div></div>
          ${local ? abilityRow(player) : ""}
          <span class="live-team-label">${esc(player.team_name || "Team")}</span>
        </div>
        ${local ? "" : abilityRow(player)}
        ${guideButton(player)}
        ${local ? `<div class="live-player-items"><div class="inventory-label">Purchased items <b>${current.length}</b></div>${items || "No items detected"}${pending ? `<div class="inventory-label">Previously seen · still in advice</div>${pending}` : ""}</div>` : ""}
        ${rosterOnly ? "" : `<div class="live-player-stats">
          <span><b>${formatStat(player.kills)}/${formatStat(player.deaths)}/${formatStat(player.assists)}</b><small>K / D / A</small></span>
          <span><b>${formatStat(player.souls)}</b><small>Net worth</small></span>
          <span><b>${formatStat(player.hero_damage)}</b><small>Hero dmg</small></span>
          <span><b>${formatStat(player.hero_healing)}</b><small>Healing</small></span>
          <span><b>${esc(ult)}</b><small>Ultimate</small></span>
        </div>
        <div class="live-player-items">Lv ${formatStat(player.level)} &middot; HP ${formatStat(player.health)}/${formatStat(player.max_health)} &middot; ${formatStat(player.wallet)} souls available</div>
        <div class="live-player-items">${items || "No items reported"}</div>`}
      </article>`;
    };
    const roster=$("liveRoster");
    if(previous?.length===players.length && roster.children.length===players.length) {
      players.forEach((player,i)=>{
        if(previous[i]!==player) roster.children[i].outerHTML=card(player);
      });
    } else roster.innerHTML=players.map(card).join("");
  }
}

let lastLocalSession;
function renderLiveDashboard(snapshot) {
  syncMatchField($("liveMatchIdInput"), snapshot, document.activeElement === $("liveMatchIdInput"));
  if (!$("tab-live").classList.contains("active")) return;
  const connectionText = $("liveConnectionText");
  const badge = $("liveConnectionBadge");
  const status = snapshot.connection_status || (snapshot.connected ? "connected" : "source_unavailable");
  const local = status === "local_game";
  const session=local && snapshot.local_context?.session;
  if(lastLocalSession && lastLocalSession!==session) $("myWallet").value="";
  lastLocalSession=session;
  renderLocalControls(local, snapshot);
  const statusLabels = {
    local_game: "My Game · local",
    in_match: snapshot.discovered ? "Auto-detected · connected" : "Broadcast connected",
    auto_detection_game_closed: "Discovery paused",
    source_unavailable: "Live source not configured",
    backend_disconnected: "Backend disconnected",
    connecting: snapshot.waiting_for_relay ? "Waiting for Valve relay" : "Connecting to live broadcast",
    auto_detection_waiting: "Waiting for your match",
    auto_detection_error: "Match discovery unavailable",
    source_error: "Live stream error",
    rate_limited: "Live API rate limit",
    relay_unavailable: snapshot.source === "watch_snapshot" ? "Roster only" : "Broadcast unavailable",
    match_ended: "Live broadcast ended",
    manual_match_required: "Enter a live match ID",
  };
  connectionText.textContent = statusLabels[status] || status.replaceAll("_", " ");
  badge.classList.toggle("pill-ok", status === "in_match");
  badge.classList.toggle("pill-warn", ["source_unavailable", "backend_disconnected", "auto_detection_error", "source_error", "relay_unavailable", "rate_limited"].includes(status));
  badge.classList.toggle("pill-neutral", !badge.classList.contains("pill-ok") && !badge.classList.contains("pill-warn"));

  $("logStatus").textContent = local ? (snapshot.log_ready ? "Listening for Buy Plan" : "Local scans available") : snapshot.local_log ? "Match ID from Deadlock log" :
    snapshot.log_ready ? "Listening for new lobby lines" : snapshot.auto_detect ? "Local log watcher inactive" : "Local detection off";
  $("launchLogged").disabled = snapshot.game_running === true;
  const searching = snapshot.auto_detect && !["connecting", "in_match", "auto_detection_game_closed", "backend_disconnected"].includes(status);
  $("watchStatus").textContent = !snapshot.auto_detect ? "Watch search off" :
    status === "auto_detection_game_closed" ? "Watch paused until Deadlock opens" :
    status === "backend_disconnected" ? "Watch unavailable" :
    status === "auto_detection_error" ? "Watch search failed" :
    !searching ? "Watch resumes after tracking" :
    snapshot.watch_checked ? "Watch search on · checked " + new Date(snapshot.watch_checked).toLocaleTimeString() : "Checking Watch...";
  const matchTitle = $("liveMatchTitle");
  const metaDetail = $("liveMetaDetail");
  if (snapshot.match_id) {
    matchTitle.textContent = `${status === "in_match" ? "Live match" : "Match"} #${snapshot.match_id}`;
    const mode = typeof snapshot.game_mode === "object"
      ? `${snapshot.game_mode.match_mode || ""} ${snapshot.game_mode.game_mode || ""}`.trim()
      : snapshot.game_mode;
    metaDetail.textContent = `${snapshot.phase || "Unknown phase"}${mode && mode !== "Unknown" ? ` · ${mode}` : ""}${snapshot.match_clock ? ` · ${snapshot.match_clock}` : ""}`;
  } else {
    matchTitle.textContent = local ? "My Game" : "No live match detected";
    metaDetail.textContent = snapshot.source_note || "Enter a current match ID, or enable automatic discovery with your SteamID3.";
  }

  const failed = status === "rate_limited" || status === "source_error" || status === "relay_unavailable";
  const rosterOnly = local || snapshot.source === "watch_snapshot";
  $("liveFallback").style.display = failed || (status === "connecting" && snapshot.waiting_for_relay) ? "inline-flex" : "none";
  if (failed && snapshot.source_note) metaDetail.textContent = snapshot.source_note;
  const players = Array.isArray(snapshot.players) ? snapshot.players : [];
  const running = status === "backend_disconnected" ? null : snapshot.game_running;
  const game = $("gamePresence");
  game.textContent = running === true ? "Deadlock running" :
    running === false ? "Deadlock closed" : "Steam status unavailable";
  game.classList.toggle("pill-ok", running === true);
  game.classList.toggle("pill-neutral", running !== true);
  const confirmed = status === "in_match" && !snapshot.stale && snapshot.account_saved &&
    players.some(player => player.is_local);
  const account = $("accountPresence");
  account.textContent = local ? "Local observations" : !snapshot.account_saved ? "Save account ID to verify" :
    confirmed ? "Your account is in this match" :
    status === "in_match" ? "Account not seen in roster" : "Waiting for roster";
  account.classList.toggle("pill-ok", Boolean(confirmed));
  account.classList.toggle("pill-neutral", !confirmed);
  $("livePlayerCount").textContent = rosterOnly ? `${players.length} listed` : failed && !players.length ? "Unavailable" : `${players.length} observed`;
  if(local) {
    const team=snapshot.local_context?.team;
    if(team!=null) $("livePlayerCount").textContent+=" · "+(team===0?"Hidden King":"Archmother");
  }
  const rosterState=[local,rosterOnly,failed,snapshot.enemy_team,snapshot.local_context?.team,JSON.stringify(snapshot.missing),JSON.stringify(snapshot.uncertain)].join("|");
  if (renderedPlayers!==players || rosterKey!==rosterState) {
    paintRoster(players,local,rosterOnly,failed,snapshot,rosterKey===rosterState ? renderedPlayers : null);
    renderedPlayers=players;
    rosterKey=rosterState;
  }
  const buyer = players.find(p => p.is_local);
  const purchase = snapshot.purchase;
  const pick = purchase?.affordable;
  const best = purchase?.best;
  let advice = "Save your numeric account ID for personalized counters.";
  if (local) advice = snapshot.analysis?.recommendations?.[0]?.name || "Add enemy observations for counter advice.";
  else if (failed) advice = "Use Live Draft for manual recommendations.";
  else if (snapshot.stale || !snapshot.connected) advice = "Waiting for live data.";
  else if (buyer && snapshot.enemy_team === buyer.team) advice = "Your team is selected as the enemy. Change the team and track again.";
  else if (buyer && !purchase) advice = "Waiting for your wallet and inventory.";
  else if (buyer && purchase) {
    advice = buyer.hero_name + " | " + formatSouls(buyer.wallet) + " available. ";
    if (pick) advice += "Buy now: " + pick.name + " (" + formatSouls(pick.cost) + "). ";
    if (!best) advice += "No unowned counters scored yet.";
    else if (best.cost > buyer.wallet) advice += "Save " + formatSouls(best.cost - buyer.wallet) + " more for " + best.name + ".";
  }
  if (!local && $("liveBuy").textContent !== advice) $("liveBuy").textContent = advice;
  const analysis = snapshot.stale ? null : snapshot.analysis;
  if (renderedAnalysis !== analysis) {
    renderThreatBars($("liveThreatBars"), analysis?.threats || []);
    renderRecommendations($("liveRecommendations"), analysis?.recommendations || []);
    $("liveRanking").innerHTML = (analysis?.enemy_ranking || []).map((enemy, index) =>
      `<div class="saved-row"><div><strong>${index + 1}. ${esc(enemy.hero)}</strong><div class="muted">${esc(enemy.reason)}</div>
        ${enemy.combination ? `<div class="pair-reason">${esc(enemy.combination.label)} · ${esc(enemy.combination.items.join(" + "))}</div>` : ""}</div><b>${Number(enemy.score).toFixed(1)}</b></div>`
    ).join("") || "Waiting for enemy signals.";
    renderedAnalysis = analysis;
  }
  renderPlaybook(snapshot);
  if(local) renderBudget(snapshot);
  const events = snapshot.timeline || [];
  const limit = state.performanceMode === "detailed" ? 60 : state.performanceMode === "performance" ? 5 : 15;
  if (renderedTimeline !== events || limit !== state.timelineLimit) {
    $("liveTimeline").innerHTML = events.slice(0, limit).map(entry =>
      `<div class="saved-row"><strong>${esc(entry.hero)}</strong><span>${esc(entry.event)}</span><time>${new Date(entry.time).toLocaleTimeString()}</time></div>`
    ).join("") || "Kills, deaths and inventory changes appear after the first snapshot.";
    renderedTimeline = events;
    state.timelineLimit = limit;
  }
  $("liveFeedNote").textContent = local ? "Steam screenshots add observed items. Manual replacement corrects mistakes and removes sold items." : snapshot.stale ? (players.length ? "Tracking paused or ended. Roster shows the last observation." : "No live data received. Live Draft is available.") :
    players.length && snapshot.enemy_team == null ? "Select the enemy team and track again, or save your account ID to enable recommendations." :
    "Spectator data can lag. Ultimate training does not indicate readiness. Sync assets for updated item mappings.";
  $("liveFeedNote").classList.remove("hidden");
}

function scheduleLiveRender() {
  if (!latestLiveSnapshot || !$("tab-live").classList.contains("active") || document.visibilityState !== "visible") return;
  if (state.liveRenderTimer) return;
  const interval = state.performanceMode === "performance" ? 1000 : state.performanceMode === "detailed" ? 100 : 250;
  const delay = Math.max(0, interval - (Date.now() - state.lastLiveRenderAt));
  state.liveRenderTimer = setTimeout(() => {
    state.liveRenderTimer = null;
    if (latestLiveSnapshot && document.visibilityState === "visible") {
      renderLiveDashboard(latestLiveSnapshot);
      state.lastLiveRenderAt = Date.now();
    }
  }, delay);
}

function connectLiveStream() {
  if (state.liveSocket && [WebSocket.OPEN, WebSocket.CONNECTING].includes(state.liveSocket.readyState)) return;
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${DESKTOP_MODE ? API_ORIGIN.replace("http", "ws") : `${scheme}://${location.host}`}/ws/live`);
  state.liveSocket = socket;
  socket.addEventListener("open", () => {
    state.liveReconnectDelay = 1000;

  });
  socket.addEventListener("message", (event) => {
    try {
      const frame = JSON.parse(event.data);
      latestLiveSnapshot = mergeLiveFrame(latestLiveSnapshot, frame);
      if(frame.patch_status || frame.delta?.patch_status) renderPatchStatus(latestLiveSnapshot.patch_status);
      if (latestLiveSnapshot.connection_status !== "local_game") stopTabScan();
      updateRecording(latestLiveSnapshot, frame.changes || frame.delta?.players || frame.players);
      scheduleLiveRender();
    } catch { /* ignore malformed stream frames */ }
  });
  socket.addEventListener("close", () => {
    if (state.liveSocket !== socket) return;
    state.liveSocket = null;
    if (recording) stopRecording("Connection lost.");
    $("recordLive").disabled = true;
    stopTabScan();
    latestLiveSnapshot = { ...latestLiveSnapshot, stale: true, connection_status: "backend_disconnected" };
    scheduleLiveRender();
    if (state.liveReconnectTimer) clearTimeout(state.liveReconnectTimer);
    state.liveReconnectTimer = setTimeout(connectLiveStream, state.liveReconnectDelay);
    state.liveReconnectDelay = Math.min(state.liveReconnectDelay * 2, 15000);
  });
}

function showToast(message, kind = "info") {
  const el = $("toast");
  el.textContent = message;
  el.classList.remove("hidden", "toast-ok");
  if (kind === "ok") el.classList.add("toast-ok");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => el.classList.add("hidden"), 4200);
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(`${API_ORIGIN}${url}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  if (!resp.ok) {
    const detail = data?.detail;
    const msg =
      (typeof detail === "string" ? detail : detail?.error) ||
      `Request failed (HTTP ${resp.status}).`;
    const tip = typeof detail === "object" && detail?.tip ? ` ${detail.tip}` : "";
    throw new Error(msg + tip);
  }
  return data;
}

async function waitForBackend() {
  if (!DESKTOP_MODE) return;
  const port = await window.__TAURI__.core.invoke("backend_port");
  API_ORIGIN = `http://127.0.0.1:${port}`;
  for (let attempt = 0; attempt < 50; attempt += 1) {
    try {
      return await apiFetch("/api/health", { cache: "no-store" });
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
  }
  throw new Error("The local Counterbuy backend did not become ready.");
}

async function loadLiveSettings() {
  const settings = await apiFetch("/api/live/settings");
  $("liveAccountId").value = settings.account_id || "";
  $("autoDetectEnabled").checked = Boolean(settings.auto_detect);
  state.performanceMode = settings.performance_mode || "balanced";
  $("performanceMode").value = state.performanceMode;
  $("liveFocus").value = settings.build_focus || "balanced";
  updateMemoryMode();
  return settings;
}

/* ---------- Tabs ---------- */

function switchTab(tabId) {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    const active = btn.dataset.tab === tabId;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabId}`);
  });
  if (tabId === "live") scheduleLiveRender();
  if (tabId === "library") guideLibrary();
  if (tabId === "library" || tabId === "draft") {
    if (!state.health) return;
    if (!state.catalogTask) state.catalogTask = loadCatalog().catch(error => {
      state.catalogTask = null;
      showToast(error.message);
    });
    if (tabId === "draft") loadSavedDrafts().catch(error => showToast(error.message));
  }
  if (tabId === "system") {
    loadSystemView();
    if (!DESKTOP_MODE) renderLocalGitInfo(state.health?.git);
  }
}

/* ---------- Shared Renderers ---------- */

function renderThreatBars(container, threats) {
  if (!threats || !threats.length) {
    container.innerHTML = `<p class="muted" style="margin:0;">No active threats detected yet.</p>`;
    return;
  }
  container.innerHTML = threats
    .map((t) => {
      const sevClass = `sev-${esc(t.severity)}`;
      const srcPreview = (t.sources || []).slice(0, 3).join(", ");
      return `
        <div class="threat-item">
          <div class="threat-row-top">
            <span class="threat-name">${esc(t.label)}</span>
            <span class="threat-score ${sevClass}">${esc(t.severity)} &bull; ${Number(t.score).toFixed(1)}</span>
          </div>
          <div class="bar-track">
            <div class="bar-fill ${sevClass}" style="width: ${Math.max(8, t.percent || 0)}%"></div>
          </div>
          ${srcPreview ? `<div class="threat-sources">${esc(srcPreview)}</div>` : ""}
        </div>`;
    })
    .join("");
}

function slotBadgeClass(slot) {
  if (slot === "weapon") return "badge-weapon";
  if (slot === "spirit") return "badge-spirit";
  return "badge-vitality";
}

function priorityLabel(priority) {
  if (priority === "must_buy") return "Must Buy";
  if (priority === "high") return "High Priority";
  return "Situational";
}

function renderRecommendations(container, recs) {
  if (!recs || !recs.length) {
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">&#9670;</div>
        <h3>No counter recommendations yet</h3>
        <p>Select enemy heroes or loosen the Soul budget filter to see verified counter-items.</p>
      </div>`;
    return;
  }

  container.innerHTML = recs
    .map((rec, idx) => {
      const slot = rec.slot_type || "vitality";
      const tierText = rec.tier ? `Tier ${rec.tier}` : "Shop Upgrade";
      const costText = formatSouls(rec.cost);
      const ex = rec.explanation || {};
      return `
        <article class="rec-card priority-${esc(rec.priority)}">
          <div class="rec-top">
            <div class="rec-title-group">
              <div class="rec-rank">${idx + 1}</div>
              <div>
                <div class="rec-name">${shopIcon(rec)}${esc(rec.name)}</div>
                <div class="rec-badges">
                  <span class="badge ${slotBadgeClass(slot)}">${esc(slot.toUpperCase())}</span>
                  <span class="badge">${esc(tierText)} &bull; ${esc(costText)}</span>
                  ${rec.is_active ? `<span class="badge badge-active">ACTIVE</span>` : ""}
                  <span class="badge">${esc(priorityLabel(rec.priority))}</span>
                </div>
              </div>
            </div>
            <div class="rec-score-box">
              <div class="rec-score-val">${Number(rec.score).toFixed(1)}</div>
              <div class="rec-score-label">Counter Score</div>
            </div>
          </div>

          <div class="rec-targets"><span>Counters</span> ${esc(ex.who_it_counters || "Enemy team")}</div>
          <details class="rec-reasons" ${idx===0 || container.id!=="liveRecommendations" ? "open" : ""}>
          <summary>Why &amp; when to buy</summary>
          <div class="rec-explain">
            <div class="explain-row">
              <span class="explain-key">Why Buy</span>
              <span class="explain-val">${esc(ex.why || rec.description)}</span>
            </div>
            <div class="explain-row">
              <span class="explain-key">When To Buy</span>
              <span class="explain-val">${esc(ex.when || "")}</span>
            </div>
          </div>
          </details>
        </article>`;
    })
    .join("");
}

function renderPhasePlan(container, plan) {
  const rows = [
    ["Early / Lane (800–1,600)", plan?.early || []],
    ["Mid Game (1,600–3,200)", plan?.mid || []],
    ["Late Game (3,200–6,400)", plan?.late || []],
  ];
  container.innerHTML = rows
    .map(
      ([label, items]) => `
        <div class="phase-row">
          <div class="phase-label">${esc(label)}</div>
          <div class="phase-items">${items.length ? items.map(esc).join(" &rarr; ") : "No items in this bracket"}</div>
        </div>`
    )
    .join("");
}

/* ---------- Bootstrap ---------- */

let lastCatalogSync = null;
function renderPatchStatus(status) {
  const build=status.build;
  $("steamBuild").textContent=build ? "Steam build "+build : "Steam build unavailable";
  const last=status.success ? "Last catalog sync "+new Date(status.success*1000).toLocaleString()+"." : "Using the bundled catalog.";
  const warning=status.failed ? "Update failed. Previous data kept. " :
    build && build!==status.synced_build ? "Game data refresh pending. " : "";
  const changes=status.changed || status.removed || status.affected
    ? " Since the bundled guide · "+status.changed+" new or changed records, "+status.removed+" removed, "+status.affected+" hero kits to review." : "";
  $("patchInfo").textContent=status.checking ? "Checking the public catalog…" : warning+last+changes;
  if(status.success && lastCatalogSync!==status.success) {
    const refresh=lastCatalogSync!==null || guideData || state.catalogTask || state.health?.last_sync_at==null;
    lastCatalogSync=status.success;
    guideData=null;
    if(refresh) {
      loadHealth().catch(()=>{});
      if(state.catalogTask) state.catalogTask=loadCatalog().catch(()=>{state.catalogTask=null;});
      if($("tab-library").classList.contains("active")) guideLibrary();
      if($("guideDialog").open) $("guideDialog").close();
    }
  }
  if(!warning && !changes && status.success) {
    $("dataSourceBadge").textContent="Catalog synced";
    $("dataSourceBadge").title=last;
  }
  if(warning || changes) {
    $("dataSourceBadge").textContent=warning ? "Catalog pending" : "Patch review";
    $("dataSourceBadge").title=warning+changes;
  }
}

async function loadHealth(initial) {
  const data = initial ?? await apiFetch("/api/health");
  state.health = data;
  if (DESKTOP_MODE) $("updateStatusTag").textContent = `v${data.version || "unknown"}`;
  const pill = $("dataSourceBadge");
  const isLive = data.data_source === "deadlock_api_v1" || data.data_source === "deadlock_api_v2";
  pill.classList.toggle("pill-live", isLive);
  pill.innerHTML = `<span class="dot"></span><span>${isLive ? "Live API Synced" : "Verified Baseline"}</span>`;
  if (latestLiveSnapshot?.patch_status) renderPatchStatus(latestLiveSnapshot.patch_status);
  if (!DESKTOP_MODE && data.git) renderLocalGitInfo(data.git);
  return data;
}

/* ---------- GitHub Auto-Updater ---------- */

function renderLocalGitInfo(git) {
  if (!git) return;
  const tag = $("updateStatusTag");
  const meta = $("updateMeta");
  if (!git.is_git_repo) {
    tag.textContent = `v${git.version || "0.1.0"}`;
    meta.innerHTML = `<span class="muted">Not connected to a Git repo.</span>`;
    return;
  }
  tag.textContent = `v${git.version || "0.1.0"} · ${git.commit || "unknown"}`;
  const repoLink = git.repo_web_url
    ? `<a href="${esc(git.repo_web_url)}" target="_blank" rel="noopener noreferrer">${esc(git.repo_web_url.replace("https://github.com/", ""))}</a>`
    : `<span class="muted">No origin remote</span>`;
  const dirtyBadge = git.dirty ? `<span class="badge badge-warn">Local edits detected</span>` : `<span class="badge badge-ok">Clean</span>`;
  meta.innerHTML = `
    <span>Branch: <strong>${esc(git.branch)}</strong></span>
    <span class="divider-dot">&bull;</span>
    <span>Repo: ${repoLink}</span>
    ${dirtyBadge}
  `;
}

function setUpdateMessage(text, kind = "") {
  const box = $("updateMessage");
  box.textContent = text;
  box.className = "update-message";
  if (kind) box.classList.add(kind);
}

let pendingVersion = null;
let updating = false;

async function checkDesktopForUpdates(silent = false, install = null) {
  if (updating) return;
  updating = true;
  const check = $("checkUpdateBtn");
  const apply = $("downloadReleaseBtn");
  check.disabled = apply.disabled = true;
  check.textContent = install ? "Updating..." : "Checking...";
  if (install) setUpdateMessage("Downloading and verifying the update. Counterbuy will close and restart. Live tracking will stop.");
  try {
    const installed = await window.__TAURI__.app.getVersion();
    $("updateStatusTag").textContent = "v" + installed;
    $("updateMeta").textContent = "Installed v" + installed;
    const result = await window.__TAURI__.core.invoke("desktop_update", { install });
    pendingVersion = result?.[0] || null;
    $("updateAvailableBtn").classList.toggle("hidden", !pendingVersion);
    $("incomingCommitsList").textContent = result?.[1] || "";
    apply.classList.toggle("hidden", !pendingVersion);
    if (pendingVersion) {
      $("updateBadgeText").textContent = "v" + pendingVersion + " available";
      setUpdateMessage("Version " + pendingVersion + " is available. Finish your match before restarting.", "ok");
    } else {
      setUpdateMessage("You have the latest desktop version.", "ok");
    }
  } catch (error) {
    setUpdateMessage("Update " + (install ? "installation" : "check") + " failed. " + String(error), "warn");
    if (!silent) showToast("See App Updates for details.");
  } finally {
    updating = false;
    check.disabled = apply.disabled = false;
    check.textContent = "Check for Updates";
  }
}

async function checkForAppUpdates(silent = false) {
  if (DESKTOP_MODE) return checkDesktopForUpdates(silent);
  const btn = $("checkUpdateBtn");
  if (!silent) {
    btn.disabled = true;
    btn.textContent = "Checking...";
  }
  try {
    const res = await apiFetch("/api/update/check");
    renderLocalGitInfo(res);
    const applyBtn = $("applyUpdateBtn");
    const headerBtn = $("updateAvailableBtn");
    const list = $("incomingCommitsList");

    if (res.update_available) {
      headerBtn.classList.remove("hidden");
      $("updateBadgeText").textContent = `${res.behind_count} Update${res.behind_count > 1 ? "s" : ""}`;
      applyBtn.classList.toggle("hidden", !res.can_apply);
      applyBtn.textContent = `Update Now (${res.behind_count})`;
      setUpdateMessage(res.message, res.dirty ? "warn" : "ok");
      list.innerHTML = (res.incoming_commits || [])
        .map(
          (c) => `
            <div class="saved-row">
              <div class="saved-meta">
                <div class="saved-title">${esc(c.message)}</div>
                <div class="saved-sub"><code>${esc(c.hash)}</code> &bull; ${esc(c.date)}</div>
              </div>
            </div>`
        )
        .join("");
      if (!silent) showToast(`${res.behind_count} update(s) available on GitHub!`, "ok");
    } else {
      headerBtn.classList.add("hidden");
      applyBtn.classList.add("hidden");
      list.innerHTML = "";
      if (!silent) {
        setUpdateMessage(res.message, "ok");
        showToast(res.message, "ok");
      }
    }
  } catch (err) {
    if (!silent) {
      setUpdateMessage(err.message, "warn");
      showToast(err.message);
    }
  } finally {
    if (!silent) {
      btn.disabled = false;
      btn.textContent = "Check for Updates";
    }
  }
}

async function applyAppUpdate() {
  const btn = $("applyUpdateBtn");
  btn.disabled = true;
  btn.textContent = "Updating...";
  try {
    const res = await apiFetch("/api/update/apply", { method: "POST" });
    setUpdateMessage(res.message, "ok");
    if (res.updated) {
      btn.classList.add("hidden");
      $("updateAvailableBtn").classList.add("hidden");
      $("incomingCommitsList").innerHTML = "";
      $("restartAppBtn").classList.remove("hidden");
      showToast("Updated from GitHub! Click Restart & Reload.", "ok");
    } else {
      showToast(res.message, "ok");
    }
    await loadHealth();
  } catch (err) {
    setUpdateMessage(err.message, "warn");
    showToast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Update Now";
  }
}

async function restartAndReloadApp() {
  const btn = $("restartAppBtn");
  btn.disabled = true;
  btn.textContent = "Restarting...";
  setUpdateMessage("Restarting server and waiting for it to come back online...", "ok");
  try {
    await apiFetch("/api/update/restart", { method: "POST" });
  } catch {
    // Expected if the server shuts down while closing the socket
  }
  const deadline = Date.now() + 25000;
  const poll = async () => {
    try {
      const resp = await fetch(`${API_ORIGIN}/api/health`, { cache: "no-store" });
      if (resp.ok) {
        window.location.reload();
        return;
      }
    } catch {
      // Still restarting
    }
    if (Date.now() < deadline) {
      setTimeout(poll, 700);
    } else {
      setUpdateMessage("Server took too long to restart. Run start.bat to relaunch manually.", "warn");
      btn.disabled = false;
      btn.textContent = "Restart & Reload";
    }
  };
  setTimeout(poll, 1400);
}

async function loadCatalog() {
  const [heroData, itemData, threatData] = await Promise.all([
    apiFetch("/api/heroes"),
    apiFetch("/api/items"),
    apiFetch("/api/threats"),
  ]);
  state.heroes = heroData.heroes || [];
  state.items = itemData.items || [];
  state.threatLabels = threatData.threats || {};
  renderDraftPickers();
  renderLibrary();
}

/* ---------- Match Analyzer ---------- */

async function analyzeMatch(matchId) {
  const errorBox = $("matchError");
  errorBox.classList.add("hidden");

  const enemyTeam = $("matchEnemyTeam").value;
  const buildFocus = $("matchBuildFocus").value;
  const maxCost = $("matchMaxCost").value;
  const params = new URLSearchParams({ enemy_team: enemyTeam, build_focus: buildFocus });
  if (maxCost) params.set("max_cost", maxCost);

  const btn = $("analyzeMatchBtn");
  btn.disabled = true;
  btn.textContent = "Analyzing...";

  try {
    const data = await apiFetch(`/api/matches/${encodeURIComponent(matchId)}?${params}`);
    state.currentMatchId = matchId;
    $("matchIdInput").value = matchId;

    $("matchEmptyState").classList.add("hidden");
    $("matchResults").classList.remove("hidden");

    const meta = data.match;
    const banner = $("matchMetaBanner");
    banner.classList.remove("hidden");
    const sourceLabel =
      data.source === "demo_sample"
        ? "Offline Demo Match"
        : data.cached
          ? "Cached Deadlock API Match"
          : "Live Deadlock API Match";
    banner.innerHTML = `
      <div><strong>Match #${esc(meta.match_id)}</strong> &bull; Duration: <strong>${esc(formatDuration(meta.duration_s))}</strong> &bull; Analyzing <strong>${esc(data.enemy_team_name)}</strong></div>
      <div class="badge ${data.source === "demo_sample" ? "badge-warn" : "badge-ok"}">${esc(sourceLabel)}</div>
    `;

    const analysis = data.analysis;
    $("threatCountTag").textContent = `${analysis.threats.length} Active`;
    $("enemyTeamTag").textContent = data.enemy_team_name;
    $("matchCandidatesTag").textContent = `${analysis.total_candidates_evaluated} Counters Scored`;

    renderThreatBars($("matchThreatBars"), analysis.threats);
    renderPhasePlan($("matchPhasePlan"), analysis.phase_plan);
    renderRecommendations($("matchRecommendations"), analysis.recommendations);

    const enemyPlayers = meta.teams?.[String(data.enemy_team)]?.players || [];
    $("matchEnemyRoster").innerHTML = enemyPlayers
      .map((p) => {
        const itemsHtml = purchases(p.active_items);
        return `
          <div class="roster-card">
            <div class="roster-top">
              ${portrait(p.hero_id, p.hero_name)}
              <div class="roster-identity">
                <div class="roster-hero">${esc(p.hero_name)}</div>
                <div class="roster-player">${esc(p.player_name)}</div>
              </div>
              <div class="roster-stats">
                <span>${p.kills}/${p.deaths}/${p.assists}</span>
                <span>${Number(p.net_worth || 0).toLocaleString()}</span>
              </div>
            </div>
            ${itemsHtml ? `<div class="roster-items">${itemsHtml}</div>` : `<div class="sold-note">No active threat items recorded</div>`}
            ${abilityRow(p,true)}
            ${guideButton(p)}
            ${p.unknown_count ? `<div class="sold-note">${p.unknown_count} unlisted entries. Sync assets to refresh.</div>` : ""}
            ${p.sold_items_count > 0 ? `<div class="sold-note">${p.sold_items_count} sold/upgraded item(s) excluded from analysis</div>` : ""}
          </div>`;
      })
      .join("");
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Analyze";
  }
}

/* ---------- Live Draft ---------- */

function renderDraftPickers() {
  const search = ($("draftHeroSearch").value || "").toLowerCase().trim();
  const filteredHeroes = state.heroes.filter((h) => h.name.toLowerCase().includes(search));

  $("draftHeroGrid").innerHTML = filteredHeroes
    .map((h) => {
      const selected = state.draftHeroes.has(h.class_name);
      const topTags = Object.keys(h.threat_tags || {})
        .slice(0, 2)
        .map((k) => state.threatLabels[k]?.short || k)
        .join(" · ");
      return `
        <button type="button" class="hero-tile ${selected ? "selected" : ""}" data-hero="${esc(h.class_name)}">
          ${portrait(h.external_id, h.name)}<div class="hero-tile-name">${esc(h.name)}</div>
          <div class="hero-tile-tags">${esc(topTags || "General")}</div>
        </button>`;
    })
    .join("");

  $("draftHeroGrid").querySelectorAll("[data-hero]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.hero;
      if (state.draftHeroes.has(key)) {
        state.draftHeroes.delete(key);
      } else {
        if (state.draftHeroes.size >= 6) {
          showToast("Deadlock teams have 6 enemy heroes max.");
          return;
        }
        state.draftHeroes.add(key);
      }
      renderDraftPickers();
      runDraftAnalysis();
    });
  });

  const threatItems = state.items.filter((it) => Object.keys(it.threat_tags || {}).length > 0);
  $("draftItemChips").innerHTML = threatItems
    .map((it) => {
      const selected = state.draftItems.has(it.class_name);
      return `<button type="button" class="chip-btn ${selected ? "selected" : ""}" data-item="${esc(it.class_name)}">${shopIcon(it)}${esc(it.name)}</button>`;
    })
    .join("");

  $("draftItemChips").querySelectorAll("[data-item]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.item;
      if (state.draftItems.has(key)) state.draftItems.delete(key);
      else state.draftItems.add(key);
      renderDraftPickers();
      runDraftAnalysis();
    });
  });

  $("draftHeroCount").textContent = `${state.draftHeroes.size} / 6`;
  $("draftItemCount").textContent = `${state.draftItems.size} Selected`;
}

const draftChannel = DESKTOP_MODE ? new BroadcastChannel("counterbuy-draft") : null;
let draftAnalysis = null, draftRevision = 0;
function broadcastDraft() {
  draftChannel?.postMessage({draft: $("draftOverlay").checked ? draftAnalysis : null});
}

async function runDraftAnalysis() {
  const revision = ++draftRevision;
  draftAnalysis = null;
  broadcastDraft();
  if (state.draftHeroes.size === 0 && state.draftItems.size === 0) {
    $("draftThreatTag").textContent = "Pick heroes to analyze";
    $("draftThreatBars").innerHTML = `<p class="muted" style="margin:0;">Select up to 6 enemy heroes or items on the left.</p>`;
    renderRecommendations($("draftRecommendations"), []);
    return;
  }

  const maxCost = $("draftMaxCost").value;
  const payload = {
    enemy_heroes: [...state.draftHeroes],
    enemy_items: [...state.draftItems],
    build_focus: $("draftBuildFocus").value,
    max_cost: maxCost ? Number(maxCost) : null,
    limit: 8,
  };

  try {
    const data = await apiFetch("/api/draft/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (revision !== draftRevision) return;
    const analysis = data.analysis;
    draftAnalysis = analysis;
    broadcastDraft();
    $("draftThreatTag").textContent = `${analysis.threats.length} Active Threats`;
    renderThreatBars($("draftThreatBars"), analysis.threats);
    renderRecommendations($("draftRecommendations"), analysis.recommendations);
  } catch (err) {
    showToast(err.message);
  }
}

async function loadSavedDrafts() {
  const data = await apiFetch("/api/drafts");
  const drafts = data.drafts || [];
  $("savedDraftsCount").textContent = String(drafts.length);
  if (!drafts.length) {
    $("savedDraftsList").innerHTML = `<p class="muted" style="margin:0;font-size:12px;">No saved drafts yet.</p>`;
    return;
  }
  $("savedDraftsList").innerHTML = drafts
    .map(
      (d) => `
        <div class="saved-row">
          <div class="saved-meta">
            <div class="saved-title">${esc(d.name)}</div>
            <div class="saved-sub">${d.enemy_heroes.length} heroes &bull; ${d.enemy_items.length} items &bull; ${esc(d.build_focus)}</div>
          </div>
          <div class="saved-actions">
            <button class="btn btn-ghost btn-sm" data-load-draft="${d.id}">Load</button>
            <button class="btn btn-danger-ghost" data-del-draft="${d.id}">Delete</button>
          </div>
        </div>`
    )
    .join("");

  $("savedDraftsList").querySelectorAll("[data-load-draft]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = drafts.find((d) => String(d.id) === btn.dataset.loadDraft);
      if (!target) return;
      state.draftHeroes = new Set(target.enemy_heroes);
      state.draftItems = new Set(target.enemy_items);
      $("draftBuildFocus").value = target.build_focus || "balanced";
      renderDraftPickers();
      runDraftAnalysis();
      showToast(`Loaded draft "${target.name}".`, "ok");
    });
  });

  $("savedDraftsList").querySelectorAll("[data-del-draft]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/drafts/${btn.dataset.delDraft}`, { method: "DELETE" });
        await loadSavedDrafts();
        showToast("Draft deleted.", "ok");
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}

/* ---------- Counter Library ---------- */

function renderLibrary() {
  const search = ($("librarySearch").value || "").toLowerCase().trim();
  const slot = $("librarySlotFilter").value;
  const countersOnly = $("libraryCountersOnly").checked;

  const filtered = state.items.filter((it) => {
    if (countersOnly && Object.keys(it.counter_tags || {}).length === 0) return false;
    if (slot && it.slot_type !== slot) return false;
    if (search) {
      const hay = `${it.name} ${it.description} ${it.buy_timing}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  if (!filtered.length) {
    $("libraryGrid").innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><h3>No items match your filters</h3><p>Try clearing the search box or unchecking "Counters Only".</p></div>`;
    return;
  }

  $("libraryGrid").innerHTML = filtered
    .map((it) => {
      const tags = Object.keys(it.counter_tags || {})
        .map((k) => `<span class="badge">${esc(state.threatLabels[k]?.short || k)}</span>`)
        .join("");
      return `
        <article class="lib-card">
          <div>
            <h3>${shopIcon(it)}${esc(it.name)}</h3>
            <div class="rec-badges">
              <span class="badge ${slotBadgeClass(it.slot_type)}">${esc(it.slot_type.toUpperCase())}</span>
              <span class="badge">${it.tier ? `T${it.tier}` : "—"} &bull; ${esc(formatSouls(it.cost))}</span>
              ${it.is_active ? `<span class="badge badge-active">ACTIVE</span>` : ""}
            </div>
          </div>
          <p class="lib-desc">${esc(it.description)}</p>
          ${tags ? `<div class="rec-badges">${tags}</div>` : ""}
          <div class="lib-timing">${esc(it.buy_timing || `Source: ${it.source}`)}</div>
        </article>`;
    })
    .join("");
}

/* ---------- System & Sync ---------- */

async function loadSystemView() {
  const [health, matchesData] = await Promise.all([loadHealth(), apiFetch("/api/matches")]);
  const c = health.counts || {};
  $("systemStats").innerHTML = [
    ["Heroes Loaded", c.heroes],
    ["Shop Upgrades", c.shop_items],
    ["Counter Rules", c.counter_items],
    ["Cached Matches", c.cached_matches],
    ["Data Source", (health.data_source === "deadlock_api_v1" || health.data_source === "deadlock_api_v2") ? "Live API" : "Baseline"],
  ]
    .map(
      ([label, val]) => `
        <div class="stat-card">
          <div class="stat-label">${esc(label)}</div>
          <div class="stat-val">${esc(val ?? 0)}</div>
        </div>`
    )
    .join("");

  $("roadmapList").innerHTML = (health.live_tracking_roadmap || [])
    .map((item) => {
      const badgeClass = item.status === "ready" ? "badge-ok" : "badge-warn";
      return `
        <div class="roadmap-item">
          <div class="roadmap-top">
            <span class="roadmap-name">${esc(item.name)}</span>
            <span class="badge ${badgeClass}">${esc(item.phase)}</span>
          </div>
          <div class="muted" style="font-size:12px;">${esc(item.notes)}</div>
        </div>`;
    })
    .join("");

  const matches = matchesData.matches || [];
  $("cachedMatchesTag").textContent = String(matches.length);
  $("cachedMatchesList").innerHTML = matches.length
    ? matches
        .map(
          (m) => `
            <div class="saved-row">
              <div class="saved-meta">
                <div class="saved-title">Match #${esc(m.match_id)}</div>
                <div class="saved-sub">${esc(formatDuration(m.duration_s))} &bull; ${esc(m.source)}</div>
              </div>
              <button class="btn btn-ghost btn-sm" data-open-match="${esc(m.match_id)}">Open</button>
            </div>`
        )
        .join("")
    : `<p class="muted" style="margin:0;">No matches cached yet.</p>`;

  $("cachedMatchesList").querySelectorAll("[data-open-match]").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchTab("match");
      analyzeMatch(Number(btn.dataset.openMatch));
    });
  });
}

/* ---------- Events ---------- */

async function diagnostics() {
  const button=$("refreshDiagnostics"), output=$("diagnostics");
  button.disabled=true;
  try {
    const data=await apiFetch("/api/performance",{signal:AbortSignal.timeout(4000)});
    const {working_set_mb:ram,cpu_percent_sample:cpu}=data.process;
    const metric=data.local_recommendation;
    const rows=[
      state.liveSocket?.readyState===WebSocket.OPEN?"Stream connected":"Stream disconnected",
      tabEnabled?"Watching Steam":"Watcher off",
      $("tabStatus").dataset.duration ? "Last scan "+$("tabStatus").dataset.duration+" ms" : "No timed scan yet",
      "Backend RAM "+(ram==null?"unavailable":ram+" MB"),
      "CPU "+(cpu==null?"awaiting sample":cpu+"%"),
      metric.count?"Local counters "+metric.average_ms+" ms average":"No local advice yet",
      data.websocket.recent_messages_per_minute+" socket messages in the last minute"
    ];
    output.textContent=rows.join(" · ");
  } catch(e) { output.textContent="Backend check failed. "+e.message; }
  finally { button.disabled=false; }
}

function bindEvents() {
  $("refreshDiagnostics").onclick=diagnostics;
  setupHud();
  setupInventory();
  setupTabScan();
  if (DESKTOP_MODE) {
    $("draftOverlayLabel").classList.remove("hidden");
    $("draftOverlay").addEventListener("change", broadcastDraft);
    draftChannel.onmessage = event => { if (event.data === "ready") broadcastDraft(); };
  }
  if (DESKTOP_MODE) {
    $("openOverlayBtn").classList.remove("hidden");
    $("overlaySettings").classList.remove("hidden");
    const passthrough = $("clickThrough");
    passthrough.checked = localStorage.getItem("overlay-pass") === "1";
    passthrough.addEventListener("change", async () => {
      try {
        await window.__TAURI__.core.invoke("overlay_passthrough", { enabled: passthrough.checked });
        localStorage.setItem("overlay-pass", passthrough.checked ? "1" : "0");
      } catch (err) { passthrough.checked = !passthrough.checked; showToast(String(err)); }
    });
    document.addEventListener("keydown", event => {
      if (event.ctrlKey && event.shiftKey && event.code === "KeyO" && !event.repeat) {
        event.preventDefault();
        $("openOverlayBtn").click();
      }
    });
    $("updateDescription").textContent = "Checks GitHub for the latest desktop release. Your local SQLite data stays on this PC.";
    $("applyUpdateBtn").classList.add("hidden");
    $("restartAppBtn").classList.add("hidden");
    $("openOverlayBtn").addEventListener("click", async () => {
      try { await window.__TAURI__.core.invoke("toggle_overlay", { passthrough: passthrough.checked }); }
      catch (err) { showToast(`Overlay could not open: ${err}`); }
    });
    $("updateMeta").textContent = "Checking installed version...";
    $("downloadReleaseBtn").addEventListener("click", () => {
      if (pendingVersion) checkDesktopForUpdates(false, pendingVersion);
    });
  }
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  if (DESKTOP_MODE) {
    $("launchLogged").classList.remove("hidden");
    $("launchLogged").addEventListener("click", async () => {
      try {
        await window.__TAURI__.core.invoke("launch_logged");
        showToast("Steam launch requested with -condebug.", "ok");
      } catch (error) { showToast(String(error)); }
    });
    $("steamAccount").classList.remove("hidden");
    $("steamAccount").addEventListener("click", async () => {
      const id = await window.__TAURI__.core.invoke("steam_account").catch(() => null);
      if (!id) return showToast("Sign into Steam or enter your numeric account ID.");
      $("liveAccountId").value = id;
      $("autoDetectEnabled").checked = true;
      showToast("Check the Steam account ID, then Save to search public matches.", "ok");
    });
  }
  const field = $("liveMatchIdInput");
  field.addEventListener("input", () => {
    if (field.value || field.validity.badInput) field.dataset.editing = "1";
    else delete field.dataset.editing;
  });
  field.addEventListener("blur", scheduleLiveRender);
  $("recordLive").addEventListener("click", () => {
    if (recording) return stopRecording("Stopped.");
    if (statLog?.lines.length && !window.confirm("Replace the previous in-memory recording?")) return;
    statLog = createStatLog(latestLiveSnapshot.match_id);
    recording = true;
    $("recordLive").textContent = "Stop recording";
    $("exportLive").disabled = true;
    $("recordNote").textContent = "Recording stat and item changes locally, up to 8 MiB. Stop to export.";
    updateRecording(latestLiveSnapshot, latestLiveSnapshot.players);
  });
  $("exportLive").addEventListener("click", () => {
    if (!statLog?.lines.length) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(statLog.lines, {type: "application/x-ndjson"}));
    a.download = "Counterbuy-" + statLog.matchId + ".jsonl";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  });
  $("liveFallback").addEventListener("click", () => switchTab("draft"));
  $("autoDetectForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const accountId = $("liveAccountId").value ? Number($("liveAccountId").value) : null;
    try {
      await apiFetch("/api/live/settings", {
        method: "POST",
        body: JSON.stringify({
          auto_detect: $("autoDetectEnabled").checked,
          account_id: accountId,
          build_focus: $("liveFocus").value,
          performance_mode: $("performanceMode").value,
        }),
      });
      if ($("autoDetectEnabled").checked) delete field.dataset.editing;
      state.performanceMode = $("performanceMode").value;
      updateMemoryMode();
      scheduleLiveRender();
      showToast("Live settings saved.", "ok");
    } catch (error) { showToast(error.message); }
  });
  $("partyForm").addEventListener("submit", async event => {
    event.preventDefault();
    const party = $("partyId").value.trim();
    const result = $("partyResult");
    if (!/^[0-9]{1,19}$/.test(party) || BigInt(party) < 1n || BigInt(party) > 9223372036854775807n) {
      result.textContent = "Enter a valid numeric party ID.";
      return;
    }
    const original = field.value;
    $("findParty").disabled = true;
    result.textContent = "Looking up the party...";
    try {
      const {match_id} = await apiFetch("/api/live/custom-match?party_id=" + party, {cache: "no-store"});
      if (party !== $("partyId").value.trim() || original !== field.value || field === document.activeElement) {
        result.textContent = "Inputs changed. Look up the party again.";
        return;
      }
      field.dataset.editing = "1";
      field.value = String(match_id);
      result.textContent = "Found match #" + match_id + ". Choose Track Match. A spectator slot alone does not guarantee player data.";
    } catch (error) { result.textContent = error.message; }
    finally { $("findParty").disabled = false; }
  });
  $("manualLiveForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const account = $("liveAccountId");
    if (!account.reportValidity()) return;
    const matchId = Number($("liveMatchIdInput").value);
    if (!Number.isSafeInteger(matchId) || matchId <= 0) { showToast("Enter a valid live match ID."); return; }
    try {
      await apiFetch("/api/live/connect", { method: "POST", body: JSON.stringify({ match_id: matchId, auto_detect: $("autoDetectEnabled").checked, account_id: account.value ? Number(account.value) : undefined, enemy_team: $("liveEnemy").value === "" ? null : Number($("liveEnemy").value) }) });
      delete field.dataset.editing;
      showToast(`Manual tracking started for ${matchId}.`, "ok");
    } catch (error) { showToast(error.message); }
  });
  $("stopLiveTrackingBtn").addEventListener("click", async () => {
    try { await apiFetch("/api/live", { method: "DELETE" }); $("autoDetectEnabled").checked = false; showToast("Live tracking stopped."); }
    catch (error) { showToast(error.message); }
  });

  $("matchForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const raw = $("matchIdInput").value.trim();
    if (!/^\d+$/.test(raw)) {
      const err = $("matchError");
      err.textContent = "Please enter a valid numeric Deadlock Match ID.";
      err.classList.remove("hidden");
      return;
    }
    analyzeMatch(Number(raw));
  });

  $("historyBtn").addEventListener("click", async () => {
    const box = $("historyList");
    if (!box.classList.contains("hidden")) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    box.textContent = "Loading recent matches...";
    try {
      const {matches} = await apiFetch("/api/recent-matches");
      box.innerHTML = matches.map((m, i) => `<button class="history-row" data-index="${i}">
        ${portrait(m.hero_id, m.hero_name)}<strong>${esc(m.hero_name)}</strong>
        <span>${formatStat(m.kills)} / ${formatStat(m.deaths)} / ${formatStat(m.assists)}</span>
        <span>${m.start_time ? new Date(m.start_time * 1000).toLocaleString() : ""}</span>
        <span>Analyze #${esc(m.match_id)} &rarr;</span></button>`).join("") || "No public matches found.";
      box.querySelectorAll("button").forEach(button => button.addEventListener("click", () => {
        const match = matches[button.dataset.index];
        $("matchEnemyTeam").value = String(match.enemy_team);
        box.classList.add("hidden");
        analyzeMatch(match.match_id);
      }));
    } catch (err) { box.textContent = err.message; }
  });

  $("loadDemoBtn").addEventListener("click", () => {
    if (state.health?.demo_match_id) analyzeMatch(state.health.demo_match_id);
  });

  ["matchEnemyTeam", "matchBuildFocus", "matchMaxCost"].forEach((id) => {
    $(id).addEventListener("change", () => {
      if (state.currentMatchId) analyzeMatch(state.currentMatchId);
    });
  });

  $("draftHeroSearch").addEventListener("input", renderDraftPickers);
  ["draftBuildFocus", "draftMaxCost"].forEach((id) => {
    $(id).addEventListener("change", runDraftAnalysis);
  });

  $("clearDraftBtn").addEventListener("click", () => {
    state.draftHeroes.clear();
    state.draftItems.clear();
    renderDraftPickers();
    runDraftAnalysis();
  });

  // Save draft modal
  const openModal = () => {
    if (state.draftHeroes.size === 0 && state.draftItems.size === 0) {
      showToast("Pick at least one hero or item before saving.");
      return;
    }
    $("saveDraftModal").classList.remove("hidden");
    $("draftNameInput").focus();
  };
  const closeModal = () => $("saveDraftModal").classList.add("hidden");

  $("saveDraftBtn").addEventListener("click", openModal);
  $("closeSaveModal").addEventListener("click", closeModal);
  $("cancelSaveModal").addEventListener("click", closeModal);
  $("saveDraftForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("draftNameInput").value.trim();
    if (!name) return;
    try {
      await apiFetch("/api/drafts", {
        method: "POST",
        body: JSON.stringify({
          name,
          enemy_heroes: [...state.draftHeroes],
          enemy_items: [...state.draftItems],
          build_focus: $("draftBuildFocus").value,
          notes: $("draftNotesInput").value.trim(),
        }),
      });
      $("draftNameInput").value = "";
      $("draftNotesInput").value = "";
      closeModal();
      await loadSavedDrafts();
      showToast(`Saved draft "${name}".`, "ok");
    } catch (err) {
      showToast(err.message);
    }
  });

  // Library filters
  ["librarySearch", "librarySlotFilter", "libraryCountersOnly"].forEach((id) => {
    $(id).addEventListener(id === "librarySearch" ? "input" : "change", renderLibrary);
  });

  // System actions
  $("checkUpstreamBtn").addEventListener("click", async () => {
    $("upstreamStatusTag").textContent = "Checking...";
    try {
      const res = await apiFetch("/api/upstream-health");
      $("upstreamStatusTag").textContent = res.reachable ? `Online (${res.latency_ms}ms)` : "Offline";
      $("upstreamMessage").textContent = res.message;
      showToast(res.message, res.reachable ? "ok" : "info");
    } catch (err) {
      $("upstreamStatusTag").textContent = "Error";
      $("upstreamMessage").textContent = err.message;
    }
  });

  $("syncAssetsBtn").addEventListener("click", async () => {
    const btn = $("syncAssetsBtn");
    btn.disabled = true;
    btn.textContent = "Syncing...";
    try {
      const res = await apiFetch("/api/sync", { method: "POST" });
      showToast(`Synced ${res.heroes_synced} heroes & ${res.items_synced} items from deadlock-api.com!`, "ok");
      await loadCatalog();
      await loadSystemView();
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Sync Live Deadlock API";
    }
  });
  // GitHub updater controls
  $("updateAvailableBtn").addEventListener("click", () => {
    switchTab("system");
    checkForAppUpdates(false);
  });
  $("checkUpdateBtn").addEventListener("click", () => checkForAppUpdates(false));
  $("applyUpdateBtn").addEventListener("click", applyAppUpdate);
  $("restartAppBtn").addEventListener("click", restartAndReloadApp);
}

async function init() {
  if (!DESKTOP_MODE) document.body.classList.remove("starting");
  try {
    bindEvents();
    bindPlaybook();
    if (DESKTOP_MODE) {
      switchTab("live");
      checkDesktopForUpdates(true);
    }
    await loadHealth(await waitForBackend());
    const activeTab = document.querySelector(".nav-tab.active")?.dataset.tab;
    if (["library", "draft"].includes(activeTab)) switchTab(activeTab);
    baseKits = await fetch("abilities/kits.json").then(r=>r.json()).catch(()=>({}));
    const settings = await loadLiveSettings();
    if (DESKTOP_MODE) {
      // Restore My Game before the first paint, independently of WebSocket timing.
      latestLiveSnapshot = await apiFetch("/api/live", {signal: AbortSignal.timeout(2500)})
        .catch(() => ({connection_status: settings.local_only ? "local_game" : "backend_disconnected", players: []}));
      renderLiveDashboard(latestLiveSnapshot);
    }
    runDraftAnalysis();
    connectLiveStream();
    // Git-based self-update applies only to the source checkout, not the packaged app.
    if (!DESKTOP_MODE) setTimeout(() => checkForAppUpdates(true), 1200);
  } catch (err) {
    showToast(`Startup error: ${err.message}`);
  } finally {
    document.body.classList.remove("starting");
  }
}

function updateMemoryMode() {
  document.documentElement.classList.toggle("quiet",document.hidden || state.performanceMode==="performance");
  if (DESKTOP_MODE) window.__TAURI__.core.invoke("memory_mode", {
    low: document.hidden || state.performanceMode !== "detailed"
  }).catch(() => {});
}

document.addEventListener("visibilitychange", () => {
  updateMemoryMode();
  if (document.visibilityState === "visible" && latestLiveSnapshot) {
    if (state.liveRenderTimer) clearTimeout(state.liveRenderTimer);
    state.liveRenderTimer = null;
    renderLiveDashboard(latestLiveSnapshot);
    state.lastLiveRenderAt = Date.now();
  }
});
document.addEventListener("DOMContentLoaded", init);
