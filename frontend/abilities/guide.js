// The full reference is loaded only when a player opens the guide.
let guideData;
const guideGroups = {
  hero:"Hero", ability:"Ability record", shop:"Scannable item",
  special:"Other shop entry", inactive:"Unlisted upgrade", weapon:"Weapon"
};
function guideButton(player) {
  return baseKits[player.hero_id] && Number.isInteger(player.hero_id)
    ? `<button class="phase-link" data-matchup="${player.hero_id}">Early · Mid · Late counters ↗</button>` : "";
}
function mergeGuidePatch(heroes,records,patch) {
  if(!patch?.heroes) return;
  for(const id of patch.removed) delete records[id];
  for(const [id,item] of Object.entries(patch.records)) {
    const old=records[id];
    const known=old?.code===item.code;
    const scannable=known && old.group==="shop" && item.group==="special";
    records[id]={...item,changed:true};
    if(scannable) records[id].group="shop";
    if(known && item.name===item.code) records[id].name=old.name;
  }
  for(const id of patch.retired) delete heroes[id];
  for(const [id,hero] of Object.entries(patch.heroes)) {
    const old=heroes[id];
    const same=old && old.kit.every((key,i)=>key===hero.kit[i]);
    heroes[id]={...hero,plan:same ? old.plan : [],changed:patch.affected.includes(id),same};
  }
}
function loadGuide() {
  if (!guideData) guideData = Promise.all(["matchups","records"].map(async file=>{
    const response=await fetch("abilities/"+file+".json");
    if(!response.ok) throw Error("Guide unavailable");
    return response.json();
  })).then(async ([heroes,records])=>{
    const patch=await apiFetch("/api/guide-patch");
    mergeGuidePatch(heroes,records,patch);
    const byCode=new Map(), rows=[];
    for(const [id,hero] of Object.entries(heroes)) {
      rows.push({id,group:"hero",name:hero.name,terms:hero.kit.map(k=>records[k].name).join(" ")});
    }
    for(const [id,record] of Object.entries(records)) {
      byCode.set(record.code,id);
      if(seasonalCodes.has(record.code)) continue;
      const owners=(record.heroes || []).map(h=>heroes[h]?.name).filter(Boolean);
      if(heroes[record.related]) owners.push(heroes[record.related].name);
      rows.push({id,group:record.group,name:record.name,terms:record.code+" "+owners.join(" ")});
    }
    rows.sort((a,b)=>Number(b.group==="hero")-Number(a.group==="hero") || a.name.localeCompare(b.name));
    return {heroes,records,byCode,rows};
  }).catch(error=>{guideData=null; throw error;});
  return guideData;
}
function guideItem(item) {
  const price=item.cost ? " · "+item.cost.toLocaleString()+" souls" : "";
  return `<strong>${shopIcon({class_name:item.code})}${esc(item.name)}${price}</strong>`;
}
function heroGuide(id,hero,records,owned) {
  const phases=hero.plan.map(([key,note],index)=>{
    const item=records[key];
    if(!item || item.group!=="shop" || item.changed || hero.changed) {
      return `<section><small>${["Early","Mid","Late"][index]} game</small>Patch review pending</section>`;
    }
    return `<section><small>${["Early","Mid","Late"][index]} game</small>
      ${guideItem(item)}${owned.includes(item.code)?"<b>Already owned</b>":""}
      <p>${esc(note)}</p></section>`;
  });
  const kit=hero.kit.map((key,index)=>{
    const skill=records[key];
    const image=hero.same===false || skill.changed ? "" : `<img width="36" height="36" src="abilities/${id}-${index}.webp" alt="">`;
    return `<article>${image}
      <div><b>${esc(skill.name)}</b><p>${esc(skill.effect || "Updated ability · description pending")}</p></div></article>`;
  });
  const related=Object.entries(records).filter(([,item])=>item.related===Number(id));
  const extras=related.map(([key,item])=>`<button class="phase-link" data-record="${key}">${esc(item.name)} ↗</button>`).join(" · ");
  return `<h2>${portrait(Number(id),hero.name)} ${esc(hero.name)}</h2>
    <div class="phase-grid">${phases.join("") || "New or changed kit · matchup review pending"}</div>
    <p class="muted">Situational picks at base prices. Check your inventory and team needs before buying.</p>
    <h3>Base abilities</h3>${kit.join("")}
    ${extras?`<details><summary>Related records · may include unused variants</summary>${extras}</details>`:""}`;
}
function recordGuide(item,heroes,records) {
  const owners=(item.heroes||[item.related]).filter(k=>heroes[k]);
  const links=owners.length<=6 ? owners.map(k=>`<button class="phase-link" data-matchup="${k}">${esc(heroes[k].name)} counters ↗</button>`).join("") : "";
  const stats=Object.entries(item.stats||{}).map(([key,value])=>esc(key)+" "+esc(value)).join(" · ");
  const [pick,tip]=item.response || [];
  const pending=item.changed || (pick && (!records[pick] || records[pick].changed));
  return `<h2>${item.group==="shop"?guideItem(item):esc(item.name)}</h2>
    <small>${guideGroups[item.group]} · ${esc(item.code)}</small>
    ${item.group==="special" && item.cost ? `<p>${item.cost.toLocaleString()} souls · availability depends on mode or event</p>` : ""}
    <p>${esc(item.effect || (stats?"":"No published effect in this snapshot."))}</p>
    ${pending?"<p>Updated record · counter review pending</p>":tip?`<section><small>How to respond</small>${pick?guideItem(records[pick]):""}<p>${esc(tip)}</p></section>`:""}
    ${stats?`<p class="muted">Catalog stats · ${stats}</p>`:""}${links}`;
}
document.addEventListener("click",async event=>{
  const button=event.target.closest("[data-matchup],[data-record],[data-lookup]");
  if(!button) return;
  const dialog=document.getElementById("guideDialog"), body=document.getElementById("guideBody");
  const {matchup,record,lookup}=button.dataset;
  const live=button.closest("#liveRoster");
  body.textContent="Loading local guide…";
  if(!dialog.open) dialog.showModal();
  dialog.scrollTop=0;
  try {
    const {heroes,records,byCode}=await loadGuide();
    const hero=heroes[matchup], item=records[record || byCode.get(lookup)];
    if(hero) body.innerHTML=heroGuide(matchup,hero,records,live ? latestLiveSnapshot?.local_context?.owned || [] : []);
    else if(item) body.innerHTML=recordGuide(item,heroes,records);
    else body.textContent="No guide for this entry in the current catalog.";
  } catch {body.textContent="Could not open the local guide. Close and try again.";}
});
async function guideLibrary() {
  let data;
  try { data=await loadGuide(); }
  catch { $("guideCount").textContent="Local guide unavailable. Reopen this tab to retry."; return; }
  let limit=12;
  function search() {
    const query=$("guideQuery").value.trim().toLowerCase(), filter=$("guideFilter").value;
    const matches=data.rows.filter(r=>filter===r.group &&
      (!query || r.id===query || (r.name+" "+r.terms).toLowerCase().includes(query)));
    $("guideCount").textContent=matches.length+" results";
    $("guideMore").hidden=limit>=matches.length;
    $("guideResults").innerHTML=matches.slice(0,limit).map(row=>{
      const hero=row.group==="hero", item=data.records[row.id];
      const icon=hero?portrait(Number(row.id),row.name):["shop","special"].includes(row.group)?shopIcon({class_name:item.code}):"";
      return `<button data-${hero?"matchup":"record"}="${row.id}">${icon}<span>${esc(row.name)}
        <small>${guideGroups[row.group]} · ${row.id}</small></span></button>`;
    }).join("");
  }
  $("guideQuery").oninput=()=>{limit=12;search();};
  $("guideFilter").onchange=()=>{
    const query=$("guideQuery");
    query.value="";
    query.placeholder={hero:"Hero name, ability or ID",ability:"Ability, hero or ID",shop:"Item name or ID"}[$("guideFilter").value];
    limit=12;
    search();
  };
  $("guideMore").onclick=()=>{limit+=24;search();};
  search();
}

// Resolve details on first inspection, without loading the guide at launch.
async function describePurchaseOrAbility(event) {
  const target=event.target.closest?.("#liveRoster .kit-ability, #liveRoster .purchases li");
  if(!target || target.dataset.described || (event.relatedTarget instanceof Node && target.contains(event.relatedTarget))) return;
  target.dataset.described="1";
  try {
    const {heroes,records,byCode}=await loadGuide();
    const code=target.querySelector("[data-lookup]")?.dataset.lookup;
    const record=records[code ? byCode.get(code) : heroes[target.dataset.kit]?.kit[target.dataset.slot]];
    if(!record || (!code && record.name!==target.getAttribute("aria-label"))) return;
    const parts=[record.name,code && target.title,record.effect,record.response?.[1]];
    target.title=parts.filter(Boolean).join("\n");
  } catch { delete target.dataset.described; }
}
document.addEventListener("mouseover",describePurchaseOrAbility);
document.addEventListener("focusin",describePurchaseOrAbility);
