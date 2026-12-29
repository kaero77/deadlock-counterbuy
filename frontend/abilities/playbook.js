let chosenPhase="", lastPlan, lastSession, olderBefore;
const phaseChannel = new BroadcastChannel("counterbuy-phase");
const phaseLabel = stage => stage ? stage[0].toUpperCase()+stage.slice(1)+" game" : "Phase unknown";
function sharePhase() {
  const wallet=latestLiveSnapshot?.connection_status==="local_game" ? liveWallet(latestLiveSnapshot) : null;
  phaseChannel.postMessage({stage:chosenPhase,session:lastSession,wallet});
}
phaseChannel.onmessage=sharePhase;
function liveWallet(snapshot) {
  if(snapshot.connection_status!=="local_game") return snapshot.players?.find(p=>p.is_local)?.wallet ?? null;
  const value=$("myWallet").valueAsNumber;
  return Number.isInteger(value) && value>=0 && value<=1000000 ? value : null;
}
function optionCard(item,wallet,full=false) {
  const cost=item.cost.toLocaleString();
  const blocked=full && !item.credit;
  const budget=blocked?"Needs slot · "+cost:wallet==null ? cost+" souls" : wallet>=item.cost ? "Buy now · "+cost : "Save "+(item.cost-wallet).toLocaleString()+" more";
  const lines=item.reasons.map(r=>`<div><b>${esc(r.hero)} · ${esc(r.ability)}</b><p>${esc(r.tip)}</p></div>`);
  return `<article class="coach-option">
    <div class="coach-name">${shopIcon(item)}<strong>${esc(item.name)}</strong>
      <span class="${!blocked && wallet!=null && wallet>=item.cost?"in-budget":""}">${esc(budget)}</span></div>
    ${item.credit ? `<p>Upgrade from ${esc(item.ingredients.join(" + "))} · ${item.credit.toLocaleString()} souls credited</p>` : ""}
    ${lines[0]}${lines.length>1?`<details><summary>+ ${lines.length-1} more matchups</summary>${lines.slice(1).join("")}</details>`:""}
  </article>`;
}
function renderPlaybook(snapshot) {
  if(!snapshot) return;
  const plan=snapshot.stale ? null : snapshot.analysis?.coach;
  const session=snapshot.match_id || snapshot.local_context?.session || (snapshot.players?.length ? snapshot.source : null);
  if(lastSession!==session) {
    chosenPhase="";
    lastSession=session;
    sharePhase();
  }
  $("saveReview").disabled=!snapshot.enemy_players?.length;
  const event=snapshot.timeline?.[0];
  const change=event ? event.hero+" · "+event.event : "";
  if($("latestChange").textContent!==change) $("latestChange").textContent=change;
  $("playbook").classList.toggle("hidden",!plan);
  if(!plan) { lastPlan=null; return; }
  const stage=chosenPhase || snapshot.stage, wallet=liveWallet(snapshot);
  const full=snapshot.local_context?.owned?.length>=12;
  if(lastPlan?.plan===plan && lastPlan.full===full && lastPlan.stage===stage && lastPlan.wallet===wallet &&
     lastPlan.choice===chosenPhase && lastPlan.source===snapshot.stage_source) return;
  lastPlan={plan,stage,wallet,full,choice:chosenPhase,source:snapshot.stage_source};
  $("phaseTitle").textContent=phaseLabel(stage)+(plan.hero?" · "+plan.hero:"");
  $("phaseSource").textContent=(chosenPhase?"Manual phase":stage?"Estimate · "+snapshot.stage_source:snapshot.stage_source)+
    (plan.preference && plan.preference!=="balanced"?" · "+plan.preference+" focus":"");
  for(const btn of document.querySelectorAll("[data-stage]")) btn.setAttribute("aria-pressed",String(btn.dataset.stage===chosenPhase));
  const choices=[...(plan.options[stage] || [])];
  if(full) choices.sort((a,b)=>Number(!!b.credit)-Number(!!a.credit));
  // Surface the best affordable alternative without losing the top overall choice.
  if(wallet!=null && choices.length>3) {
    const first=choices.findIndex(item=>(!full || item.credit) && item.cost<=wallet);
    if(first>=3) choices.splice(1,0,choices.splice(first,1)[0]);
  }
  const cards=choices.map(x=>optionCard(x,wallet,full));
  $("phasePicks").innerHTML=cards.length?cards.slice(0,3).join("")+
    (cards.length>3?`<details class="extra-picks"><summary>All other options (${cards.length-3})</summary>${cards.slice(3).join("")}</details>`:""):
    `<p class="muted">${stage?"No unowned, reviewed picks for this phase. Check the team ranking below.":"Select a phase or track three enemy builds for an estimate."}</p>`;
}
function reviewCard(row) {
  const enemies=row.enemies.map(p=>`<p><b>${esc(p.hero)}</b> · ${esc(p.items.join(", ") || "No items observed")}</p>`).join("");
  const events=row.timeline.map(e=>`<p>${new Date(e.time).toLocaleTimeString()} · ${esc(e.hero)} · ${esc(e.event)}</p>`).join("");
  return `<details class="review-entry"><summary>${new Date(row.saved_at).toLocaleString()} · ${phaseLabel(row.stage)} · ${esc(row.hero||"Team view")}</summary>
    <p>${row.match?"Match #"+esc(row.match):"My Game"} · ${row.wallet==null?"Wallet unknown":row.wallet.toLocaleString()+" souls"}</p>
    <p><b>Your purchases</b> · ${esc(row.owned.join(", ")||"None recorded")}</p>${enemies}
    <p><b>Team counters</b> · ${esc(row.counters.join(", ")||"No counters scored")}</p>
    ${row.options.map(i=>optionCard(i,row.wallet,row.owned.length>=12)).join("")}
    ${events?`<details><summary>Purchase and match timeline</summary>${events}</details>`:""}
    <button class="btn btn-ghost btn-sm" data-delete-review="${row.id}">Delete snapshot</button></details>`;
}
async function listReviews(older=false) {
  try {
    const data=await apiFetch("/api/reviews"+(older?"?before="+olderBefore:""));
    if(!older) $("reviewRows").replaceChildren();
    $("reviewRows").insertAdjacentHTML("beforeend",data.reviews.map(reviewCard).join("") || '<p class="muted">Use Save snapshot during a match to keep the current builds and advice here.</p>');
    olderBefore=data.reviews.at(-1)?.id;
    $("olderReviews").hidden=!data.more;
  } catch(e) {showToast(e.message);}
}
function bindPlaybook() {
  for(const button of document.querySelectorAll("[data-stage]")) button.onclick=()=>{
    chosenPhase=button.dataset.stage;
    renderPlaybook(latestLiveSnapshot);
    renderBudget(latestLiveSnapshot);
    sharePhase();
  };
  $("saveReview").onclick=async()=>{
    try {
      const stage=chosenPhase || latestLiveSnapshot.stage || null;
      await apiFetch("/api/reviews",{method:"POST",body:JSON.stringify({stage,wallet:liveWallet(latestLiveSnapshot)})});
      showToast("Snapshot saved to Match history.","ok");
    } catch(e) {showToast(e.message);}
  };
  $("viewReviews").onclick=()=>{$("reviewDialog").showModal();listReviews();};
  $("olderReviews").onclick=()=>listReviews(true);
  $("reviewRows").onclick=async event=>{
    const id=event.target.dataset.deleteReview;
    if(!id || !confirm("Delete this saved snapshot?")) return;
    try {await apiFetch("/api/reviews/"+id,{method:"DELETE"}); await listReviews();}
    catch(e) {showToast(e.message);}
  };
}
