const { invoke } = window.__TAURI__.core;
window.addEventListener("load", () => {
  invoke("memory_mode", {low: true}).catch(() => {});
}, {once: true});
const opacity = document.getElementById("opacity");
const storedOpacity = localStorage.getItem("counterbuy-overlay-opacity");
if (storedOpacity) opacity.value = storedOpacity;
document.documentElement.style.setProperty("--overlay-opacity", Number(opacity.value) / 100);
opacity.addEventListener("input", () => {
  document.documentElement.style.setProperty("--overlay-opacity", Number(opacity.value) / 100);
  localStorage.setItem("counterbuy-overlay-opacity", opacity.value);
});
document.getElementById("expand").addEventListener("click", () => invoke("focus_main"));
document.getElementById("close").addEventListener("click", () => invoke("toggle_overlay"));

document.addEventListener("keydown", event => {
  if (event.ctrlKey && event.shiftKey && event.code === "KeyO" && !event.repeat) {
    event.preventDefault();
    invoke("toggle_overlay");
  }
});

let snapshot = {}, phaseChoice={};
const phaseChannel=new BroadcastChannel("counterbuy-phase");
phaseChannel.onmessage=({data})=>{phaseChoice=data;render();};
phaseChannel.postMessage("request");
let draft = null;
const tabChannel=new BroadcastChannel("counterbuy-tab");
const tabNote=document.getElementById("tabNote");
tabChannel.onmessage=({data})=>{
  tabNote.textContent=String(data||"");
  tabNote.hidden=!!draft || !data || snapshot.connection_status!=="local_game";
};
tabChannel.postMessage("ready");
const drafts = new BroadcastChannel("counterbuy-draft");
drafts.onmessage = ({data}) => {
  if (data && typeof data === "object" && "draft" in data) {
    draft = data.draft;
    render();
  }
};
drafts.postMessage("ready");
let delay = 1000;
async function connect() {
  const port = await invoke("backend_port");
  const socket = new WebSocket(`ws://127.0.0.1:${port}/ws/live`);
  socket.addEventListener("message", ({ data }) => {
    delay = 1000;
    const frame = JSON.parse(data);
    if (frame.delta && !("prices" in frame.delta || "local_context" in frame.delta || "stage" in frame.delta || "analysis" in frame.delta || "connection_status" in frame.delta || "stale" in frame.delta)) return;
    snapshot = frame.delta ? {...snapshot,...frame.delta} : frame;
    render();
  });
  socket.addEventListener("close", () => {
    snapshot = {};
    render();
    setTimeout(connect, delay);
    delay = Math.min(delay * 2, 30000);
  });
}
document.addEventListener("visibilitychange", render);
function render() {
    if (document.hidden) return;
    tabNote.hidden=!!draft || !tabNote.textContent || snapshot.connection_status!=="local_game";
    document.getElementById("status").textContent = draft ? "Manual draft" : snapshot.connection_status === "local_game" ? (snapshot.local_context?.restored ? "Restored · Scan to refresh" : "My Game · local") : snapshot.connection_status === "in_match"
      ? `Match #${snapshot.match_id || "Live"}` : snapshot.connection_status === "relay_unavailable" ? "No broadcast - use Live Draft" : "Live source unavailable";
    const analysis = draft || (snapshot.stale ? null : snapshot.analysis);
    const threats = analysis?.threats || [];
    document.getElementById("threats").innerHTML = threats.length
      ? threats.slice(0, 3).map((item) => `<div class="item">${escapeHtml(item.label || item.name || "Threat")}<span class="score">${Number(item.score || 0).toFixed(1)}</span></div>`).join("")
      : "No live threat data.";
    const session=snapshot.match_id || snapshot.local_context?.session || snapshot.source;
    const stage=(session===phaseChoice.session && phaseChoice.stage) || snapshot.stage;
    const wallet=session===phaseChoice.session ? phaseChoice.wallet : null;
    const plan=draft ? {} : purchasePlan(snapshot,stage,wallet);
    const pick=plan.primary || analysis?.coach?.options[stage]?.[0];
    const ranked=analysis?.recommendations || [];
    const priority=plan.needsSlot ? "Needs slot" : plan.now ? "Buy · "+pick.cost.toLocaleString() : plan.save ? "Save "+plan.save.toLocaleString() :
      stage ? stage+" game" : "Target";
    const lead=pick ? [{...pick,priority}] : [];
    if(plan.now && plan.save) lead.push({...plan.goal,priority:"Save "+plan.save.toLocaleString()});
    const recommendations=[...lead,...ranked.filter(r=>!lead.some(i=>i.class_name===r.class_name))];
    const reason=document.getElementById("reason");
    reason.hidden=!plan.detail;
    reason.textContent=plan.detail?"Against "+plan.detail:"";
    document.getElementById("recommendations").innerHTML = recommendations.length
      ? recommendations.slice(0, 3).map((item) => `<div class="item">${shopIcon(item)}${escapeHtml(item.name || "Counter item")}<span class="score">${escapeHtml(item.priority==="must_buy" ? "Must buy" : item.priority || "")}</span></div>`).join("")
      : "No live recommendations.";

}
function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}
connect().catch(() => {
  document.getElementById("status").textContent = "Backend unavailable";
});
