const { invoke } = window.__TAURI__.core;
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

async function connect() {
  const port = await invoke("backend_port");
  const socket = new WebSocket(`ws://127.0.0.1:${port}/ws/live`);
  socket.addEventListener("message", ({ data }) => {
    const snapshot = JSON.parse(data);
    document.getElementById("status").textContent = snapshot.connection_status === "in_match"
      ? `Match #${snapshot.match_id || "Live"}` : "Live source unavailable";
    if (snapshot.stale) snapshot.analysis = null;
    const threats = snapshot.analysis?.threats || [];
    document.getElementById("threats").innerHTML = threats.length
      ? threats.slice(0, 3).map((item) => `<div class="item">${escapeHtml(item.label || item.name || "Threat")}<span class="score">${Number(item.score || 0).toFixed(1)}</span></div>`).join("")
      : "No live threat data.";
    const recommendations = snapshot.analysis?.recommendations || [];
    document.getElementById("recommendations").innerHTML = recommendations.length
      ? recommendations.slice(0, 3).map((item) => `<div class="item">${escapeHtml(item.name || "Counter item")}<span class="score">${escapeHtml(item.priority || "")}</span></div>`).join("")
      : "No live recommendations.";
  });
  socket.addEventListener("close", () => setTimeout(connect, 1500));
}
function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}
connect();
