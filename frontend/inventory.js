// Compare the center of each visible icon, ignoring borders and tier trim.
function itemVector(rgb, stride, rows=10) {
  const v = new Float32Array(rows*30);
  const mean = [0, 0, 0];
  let n = 0, energy = 0;
  for (let y=1; y<=rows; y++) for (let x=1; x<11; x++) {
    for (let c=0; c<3; c++) {
      const value = rgb[(12*y+x)*stride+c];
      v[n++] = value;
      mean[c] += value/(10*rows);
    }
  }
  for (let i=0; i<v.length; i++) {
    v[i] -= mean[i%3];
    energy += v[i] * v[i];
  }
  if (energy < v.length*14*14) return null;
  const length = Math.sqrt(energy);
  const feature = v.map(value => value/length);
  feature.mean = mean;
  feature.brightness = (mean[0]+mean[1]+mean[2])/3;
  return feature;
}

function identifyItem(features, templates, translucent=false) {
  const ranked = [];
  for (const t of templates) {
    if (!t.vector) continue;
    let best = 0;
    for (const v of features) {
      if (!v) continue;
      // Reject locks, empty backgrounds and differently colored lookalikes.
      // The Tab panel darkens icons. Preserve relative channel colors.
      const dim=translucent ? Math.min(0,Math.max(-65,v.brightness-t.vector.brightness)) : 0;
      if (v.mean.some((level,c) => Math.abs(level - dim - t.vector.mean[c]) > 29)) continue;
      let score = 0;
      for (let j=0; j<v.length; j++) score += v[j]*t.vector[j];
      best = Math.max(score,best);
    }
    ranked.push({key:t.key, name:t.name, score:best});
  }
  ranked.sort((a,b) => b.score-a.score);
  if (ranked.length < 2 || ranked[0].score < .72 || ranked[0].score-ranked[1].score < .07) return null;
  return ranked[0];
}

let previousLocal = false, localHeroes = [];
let displayedBuild="";
function renderOwned(context) {
  const panel=$("myBuild");
  panel.hidden=!context?.hero || !context.session;
  if(panel.hidden) {
    panel.open=false;
    displayedBuild="";
    return;
  }
  const {owned,session,hero}=context;
  const signature=JSON.stringify([session,hero,owned]);
  if(displayedBuild===signature) return;
  displayedBuild=signature;
  const from=$("ownedFrom"), to=$("ownedTo");
  const names=new Map(shopCatalog);
  const label=key=>names.get(key) || key.replace(/^upgrade_/,"").replaceAll("_"," ");
  $("myBuildSummary").textContent="My inventory · "+owned.length+"/12 · Edit";
  $("ownedItems").innerHTML=owned.map(key=>
    `<button type="button" data-owned="${esc(key)}" title="Edit ${esc(label(key))}">${shopIcon({class_name:key})}${esc(label(key))}</button>`
  ).join("") || "No items recognized.";
  const add=new Option("Add a purchase","");
  add.disabled=owned.length>=12;
  from.replaceChildren(add,...owned.map(key=>new Option(label(key),key)));
  from.value=add.disabled ? owned[0] : "";
  to.replaceChildren(new Option("Choose purchase",""),...shopCatalog.filter(([key])=>!owned.includes(key))
    .sort((a,b)=>a[1].localeCompare(b[1])).map(([key,name])=>new Option(name,key)));
  $("ownedStatus").textContent="Changes update prices and counters until a new scan. Select an item to replace or remove it.";
  updateEditAction();
}

function updateEditAction() {
  const remove=$("ownedFrom").value, add=$("ownedTo").value;
  $("ownedTo").options[0].textContent=remove?"Remove item":"Choose purchase";
  $("ownedApply").disabled=!remove && !add;
  $("ownedApply").textContent=remove ? add?"Replace":"Remove" : "Add item";
}

let restoredSession;
function renderRecovery(snapshot) {
  const save=snapshot.recovery, context=snapshot.local_context;
  const panel=$("recoveryPanel");
  panel.classList.toggle("hidden", !save && !context?.restored && !snapshot.recovery_warning);
  $("resumeGame").hidden=$("discardGame").hidden=!save;
  panel.dataset.token=save?.token || "";
  const text=save
    ? `Saved at ${new Date(save.at*1000).toLocaleTimeString()} · ${save.enemies} ${save.enemies===1?"enemy":"enemies"} · ${save.items} ${save.items===1?"item":"items"}. Resume only if you’re still in this match. A new scan replaces this save.`
    : context?.restored ? "Restored purchases · Scan a fresh scoreboard to update advice." : "";
  $("recoveryText").textContent=[text,snapshot.recovery_warning].filter(Boolean).join(" ");
  if(context?.restored && localHeroes.length && context.session!==restoredSession) {
    restoredSession=context.session;
    $("myHero").value=String(context.hero || "");
    $("tabSide").value=context.side || "right";
    $("tabSide").disabled=tabEnabled || !!context.hero;
  }
}

function renderLocalControls(local, snapshot) {
  renderOwned(local ? snapshot.local_context : null);
  $("tab-live").classList.toggle("my-game-active",local);
  $("localClear").classList.toggle("hidden",!local);
  $("publicHint").classList.toggle("hidden",local);
  if(local!==previousLocal) {
    const extra = [$("logOptions"),document.querySelector(".hud-panel")];
    if(local) $("manualTools").append(...extra);
    else $("liveMetaBanner").before(...extra);
    $("logOptions").open=!local;
    $("manualTools").open=!DESKTOP_MODE;
    document.querySelector(".hud-panel").open=false;
  }
  $("localTools").classList.toggle("hidden", !local);
  $("localStart").classList.toggle("hidden",local);
  $("localExit").classList.toggle("hidden",!local);
  for (const id of ["broadcastControls","autoHelp","publicParty"]) $(id).classList.toggle("hidden",local);
  $("localLabel").textContent = local ? "My Game" : "Local only · No spectator needed";
  if (!local && previousLocal) $("discardImage").click();
  if (local !== previousLocal) {
    $("hudResults").replaceChildren();
    $("hudAccept").disabled = true;
  }
  previousLocal = local;
  if (!local) return;
  renderRecovery(snapshot);
  const dropdown = $("observedHero");
  const saved = dropdown.value;
  dropdown.replaceChildren(new Option("Unassigned items","0"));
  for (const p of snapshot.players || []) {
    if (p.hero_id) dropdown.add(new Option(p.hero_name, String(p.hero_id)));
  }
  if (localHeroes.length) {
    const mine=$("myHero");
    if(mine.options.length===2) {
      for(const hero of localHeroes) mine.add(new Option(hero.name,String(hero.id)));
      mine.value=String(snapshot.local_context?.hero || "");
    }
    const group = document.createElement("optgroup");
    group.label = "Other heroes";
    for (const hero of localHeroes) {
      if (!snapshot.players.some(p => p.hero_id === hero.id)) group.append(new Option(hero.name, String(hero.id)));
    }
    dropdown.append(group);
  } else if (!dropdown.dataset.loading) {
    dropdown.dataset.loading = "1";
    apiFetch("/api/live/local/heroes").then(list => {
      localHeroes = list.sort((a,b) => a.name.localeCompare(b.name));
      if (previousLocal && localHeroes.length) renderLocalControls(true, latestLiveSnapshot);
    }).catch(() => { delete dropdown.dataset.loading; });
  }
  dropdown.value = saved;
  if (!dropdown.value) dropdown.value = "0";
  const slots=$("unresolvedSlot"), old=slots.value;
  slots.replaceChildren(new Option("Choose a slot",""));
  for(const p of snapshot.players || []) {
    if(p.hero_id<0) slots.add(new Option(p.hero_name,String(-p.hero_id)));
  }
  slots.value=old;
  if(!slots.value) slots.value="";
  $("slotCorrection").classList.toggle("hidden",slots.length===1);
}

function setupInventory() {
  for(const [button,action] of [["resumeGame","resume"],["discardGame","discard"]]) {
    $(button).onclick=async()=>{
      const token=$("recoveryPanel").dataset.token;
      if(!token) return;
      try {
        await apiFetch("/api/live/recovery",{method:"POST",body:JSON.stringify({token,action})});
      } catch(error) { showToast(error.message); }
    };
  }
  const status = $("itemStatus"), preview = $("itemPreview"), canvas = $("itemCanvas");
  const file = $("itemImage"), apply = $("applyItems"), matches = $("itemMatches");
  const ctx = canvas.getContext("2d");
  const source = document.createElement("canvas");
  const image = source.getContext("2d");
  const tile = document.createElement("canvas");
  tile.width = tile.height = 12;
  const t = tile.getContext("2d", {willReadFrequently:true});
  t.imageSmoothingQuality = "high";
  let start, box, templates, lastArea, version = 0;


  $("localExit").onclick = () => $("stopLiveTrackingBtn").click();
  $("localStart").onclick = async () => {
    try {
      await apiFetch("/api/live/local",{method:"POST"});
      $("autoDetectEnabled").checked = false;
      $("draftOverlay").checked = false;
      broadcastDraft();
      showToast("My Game enabled. Public tracking stopped.", "ok");
    } catch (error) { showToast(error.message); }
  };
  function discard() {
    version++;
    start = box = null;
    canvas.width = source.width = 0;
    matches.replaceChildren();
    preview.classList.add("hidden");
    apply.disabled = true;
    file.disabled = false;
    status.textContent = "No image retained. Scan again to update purchases.";
  }
  $("discardImage").onclick = discard;
  async function read(load) {
    discard();
    const request = version;
    file.disabled = true;
    try {
      const frame = await load(request);
      if (!frame || request !== version) { frame?.close?.(); return; }
      canvas.width = source.width = Math.min(1920, frame.width);
      canvas.height = source.height = Math.round(frame.height * source.width/frame.width);
      if (source.height > 2400) throw Error("Use a landscape game image.");
      if (frame instanceof ImageData) image.putImageData(frame,0,0);
      else { image.drawImage(frame,0,0,source.width,source.height); frame.close(); }
      ctx.drawImage(source,0,0);
      if (!templates) {
        const refs = await (await fetch("item-templates.json")).json();
        templates = refs.map(([key,name,raw]) => ({
          key,name,vector:itemVector(Uint8Array.from(atob(raw), c=>c.charCodeAt(0)),3)
        }));
      }
      if (version !== request) return;
      preview.classList.remove("hidden");
      status.textContent = "Drag a tight box around the enemy's item grid, including empty slots. Set its rows and columns.";
      if (lastArea && lastArea.width === canvas.width && lastArea.height === canvas.height) {
        box = lastArea.box;
        ctx.strokeStyle = "#53ffcb"; ctx.lineWidth = 2;
        ctx.strokeRect(...box);
        analyze();
      }
    } catch (e) { if (version === request) { discard(); status.textContent = String(e.message || e); } }
    finally { if (version === request) file.disabled = false; }
  }
  file.onchange = () => {
    const f = file.files[0];
    file.value = "";
    if (!f) return;
    if (f.size > 24000000 || !["image/jpeg","image/png","image/webp"].includes(f.type)) {
      status.textContent = "Choose a JPG, PNG or WebP under 24 MB.";
      return;
    }
    read(() => createImageBitmap(f));
  };
  function point(e) {
    const b = canvas.getBoundingClientRect();
    return [Math.max(0,Math.min(1,(e.clientX-b.left)/b.width))*canvas.width,
            Math.max(0,Math.min(1,(e.clientY-b.top)/b.height))*canvas.height];
  }
  function select(e) {
    const [x,y] = point(e);
    box = [Math.min(start[0],x),Math.min(start[1],y),Math.abs(start[0]-x),Math.abs(start[1]-y)];
    ctx.drawImage(source,0,0);
    ctx.strokeStyle = "#53ffcb"; ctx.lineWidth = 2;
    ctx.strokeRect(...box);
  }
  canvas.onpointerdown = e => { start = point(e); canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = e => { if (start) select(e); };
  canvas.onpointercancel = () => { start = null; };
  canvas.onpointerup = e => { if (start) { select(e); start = null; analyze(); } };
  $("itemCols").onchange = $("itemRows").onchange = analyze;
  function analyze() {
    if (!box) return;
    const cols = Number($("itemCols").value), rows = Number($("itemRows").value);
    const [x,y,w,h] = box;
    matches.replaceChildren(); apply.disabled = true;
    if (!$("itemCols").checkValidity() || !$("itemRows").checkValidity() ||
        !cols || !rows || cols*rows>16 || w/cols<12 || h/rows<12) {
      status.textContent = "Choose 1 to 16 slots. Use 1 column and 1 row for a single icon.";
      return;
    }
    lastArea = {width: canvas.width, height: canvas.height, box};
    const seen = new Set();
    for (let row=0; row<rows; row++) for (let col=0; col<cols; col++) {
      const vectors = [];
      for (const gap of [0,.09,.15]) {
        const a = w/(cols+(cols-1)*gap), b = h/(rows+(rows-1)*gap);
        for (const inset of [0,.035,-.035]) {
          t.clearRect(0,0,12,12);
          t.drawImage(source,x+col*a*(1+gap)+a*inset,y+row*b*(1+gap)+b*inset,
                      a*(1-2*inset),b*(1-2*inset),0,0,12,12);
          vectors.push(itemVector(t.getImageData(0,0,12,12).data,4));
        }
      }
      const item = identifyItem(vectors,templates);
      if (!item || seen.has(item.key)) continue;
      seen.add(item.key);
      const label = document.createElement("label");
      const check = document.createElement("input");
      check.type = "checkbox"; check.checked = true; check.value = item.key;
      const thumb = document.createElement("canvas");
      thumb.width = thumb.height = 40;
      thumb.getContext("2d").drawImage(source,x+col*w/cols,y+row*h/rows,w/cols,h/rows,0,0,40,40);
      label.append(check,thumb,item.name);
      matches.append(label);
    }
    apply.disabled = !seen.size;
    status.textContent = seen.size ? "Review the items and enemy. Uncheck any mistakes. Unmatched slots are skipped." :
      "No confident match. Try a tighter box and verify the grid dimensions.";
  }
  async function send(payload) {
    try {
      await apiFetch("/api/live/observe",{method:"POST",body:JSON.stringify(payload)});
      discard();
      status.textContent = "Observations updated. Only supported threat signals affect recommendations.";
    } catch (e) { status.textContent = e.message; }
  }
  $("liveRoster").addEventListener("click",event=>{
    const flagged=event.target.closest("[data-review]");
    if(flagged && previousLocal) {
      const hero=Number(flagged.dataset.hero), item=flagged.dataset.review;
      const session=latestLiveSnapshot.local_context?.session;
      const player=latestLiveSnapshot.players.find(p=>p.hero_id===hero);
      const owned=new Set(player?.active_items.map(i=>i.class_name));
      if(!session || !owned.has(item)) return;
      const choice=$("fixChoice"), apply=$("fixApply");
      $("fixDescription").textContent=player.hero_name+" · "+player.active_items.find(i=>i.class_name===item).name;
      $("fixStatus").textContent="This reading affects advice. Confirm or replace it.";
      choice.replaceChildren(...shopCatalog.filter(([k])=>k===item || !owned.has(k))
        .sort((a,b)=>a[1].localeCompare(b[1])).map(([k,n])=>new Option(n,k)));
      choice.value=item;
      choice.onchange=()=>apply.textContent=choice.value===item?"Confirm":"Replace";
      choice.onchange();
      apply.onclick=async()=>{
        apply.disabled=true;
        try {
          await apiFetch("/api/live/correct",{method:"POST",body:JSON.stringify({session,hero,item,replacement:choice.value})});
          $("fixItem").close();
          $("tabStatus").textContent="Purchase reviewed · check the roster for remaining flags.";
        } catch(e) { $("fixStatus").textContent=e.message; }
        finally { apply.disabled=false; }
      };
      $("fixItem").showModal();
      return;
    }
    const button=event.target.closest("[data-remove-item]");
    if(!button || !previousLocal) return;
    const hero=Number(button.dataset.hero);
    const player=latestLiveSnapshot.players.find(p=>p.hero_id===hero);
    if(player) send({hero,items:player.active_items.map(i=>i.class_name).filter(k=>k!==button.dataset.removeItem)});
  });
  $("ownedFrom").onchange=$("ownedTo").onchange=updateEditAction;
  $("ownedItems").onclick=event=>{
    const key=event.target.closest("[data-owned]")?.dataset.owned;
    if(!key) return;
    $("ownedFrom").value=key;
    $("ownedTo").value="";
    updateEditAction();
    $("ownedTo").focus();
  };
  $("ownedApply").onclick=async()=>{
    if(!displayedBuild) return;
    const [session,hero,expected]=JSON.parse(displayedBuild);
    const change={session,hero,expected,remove:$("ownedFrom").value || null,add:$("ownedTo").value || null};
    $("ownedApply").disabled=true;
    try {
      await apiFetch("/api/live/owned",{method:"POST",body:JSON.stringify(change)});
      showToast("Inventory updated.");
    } catch(e) {
      $("ownedStatus").textContent=e.message;
      updateEditAction();
    }
  };
  $("myWallet").oninput=()=>{renderBudget(latestLiveSnapshot);renderPlaybook(latestLiveSnapshot);sharePhase();};
  apply.onclick = () => {
    const items = [...matches.querySelectorAll("input:checked")].map(c=>c.value);
    if (items.length) send({hero:Number($("observedHero").value),items});
  };
  const manual=$("manualItem");
  $("manualTools").addEventListener("toggle",()=>{
    if(!$("manualTools").open || manual.options.length>1) return;
    for(const [key,name] of shopCatalog.slice().sort((a,b)=>a[1].localeCompare(b[1])))
      manual.add(new Option(name,key));
  });
  $("addManualItem").onclick=async()=>{
    const hero=Number($("observedHero").value);
    const player=latestLiveSnapshot?.players?.find(p=>p.hero_id===hero);
    if(!player || !manual.value) {
      status.textContent="Choose an enemy already on the roster and a purchase.";
      return;
    }
    const keys=player.active_items.map(item=>item.class_name);
    if(keys.includes(manual.value)) { status.textContent="Already on this hero."; return; }
    if(keys.length>=12) { status.textContent="Remove a sold or incorrect item first."; return; }
    await send({hero,items:[...keys,manual.value]});
  };
  $("addObserved").onclick = () => {
    const hero = Number($("observedHero").value);
    if (hero<=0) { status.textContent = "Choose an enemy hero first."; return; }
    if (latestLiveSnapshot.players.some(p => p.hero_id === hero)) return;
    send({hero, items:[]});
  };
  $("resolveSlot").onclick=async()=>{
    const hero=Number($("observedHero").value), slot=Number($("unresolvedSlot").value);
    if(hero<=0 || !slot) { status.textContent="Choose an unidentified slot and the correct hero above."; return; }
    try {
      const res=await apiFetch("/api/live/scoreboard",{method:"POST",body:JSON.stringify({scans:[{hero,slot}]})});
      status.textContent=res.updated ? "Hero identified. Observed items kept." : "Hero already assigned. Check the slot.";
    } catch(e) { status.textContent=e.message; }
  };
  $("clearEnemy").onclick = () => {
    const hero = Number($("observedHero").value);
    if (latestLiveSnapshot.players.some(p => p.hero_id === hero)) send({hero, items:[]});
  };
  $("localClear").onclick = () => { tabGeneration++; $("replaceRoster").checked=false; $("myWallet").value=""; $("tabStatus").textContent=tabEnabled ? "Ready · Hold Tab and press F12." : "Steam watcher off."; lastArea = null; send({roster:[]}); };
}

// The standard Tab view places six columns on either side of the clock.
// All coordinates are in the centered 1920-wide game HUD, independent of DPI.
function portraitFeatures(data,stride,x,y,step,bgr) {
  const luma=[],redBlue=[],green=[],alpha=[];
  for(let j=2;j<17;j++) for(let i=2;i<12;i++) {
    const k=(Math.floor((j+.5)*step+y)*stride+Math.floor((i+.5)*step+x))*4;
    const r=data[k+(bgr?2:0)], g=data[k+1], b=data[k+(bgr?0:2)];
    if(!bgr) alpha.push(data[k+3]);
    luma.push(r+2*g+b);
    redBlue.push(r-b);
    green.push(g-(r+b)/2);
  }
  return [luma,redBlue,green,alpha];
}

function correlation(x,y,mask,alpha) {
  let n=0,sx=0,sy=0,sxx=0,syy=0,sxy=0;
  for(let i=0;i<x.length;i++) {
    if(mask[i] || (alpha && alpha[i]<180)) continue;
    n++; sx+=x[i]; sy+=y[i]; sxx+=x[i]*x[i]; syy+=y[i]*y[i]; sxy+=x[i]*y[i];
  }
  if(n<52) return 0;
  return (n*sxy-sx*sy)/Math.sqrt((n*sxx-sx*sx)*(n*syy-sy*sy)) || 0;
}

// The small label under the player name identifies the hero even when a
// countdown or critical-health tint obscures the portrait. Compare only
// against playable hero names, entirely inside the screenshot worker.
const labelCache=new WeakMap();
function labelTemplates(refs) {
  if(labelCache.has(refs)) return labelCache.get(refs);
  if(typeof OffscreenCanvas==="undefined") return [];
  const canvas=new OffscreenCanvas(384,36);
  const g=canvas.getContext("2d",{willReadFrequently:true});
  const labels=[];
  for(const [id,,name] of refs) {
    for(const size of [33,34,35,36,37]) {
      g.clearRect(0,0,384,36);
      g.textAlign="center";
      g.font="bold "+size+"px Arial";
      g.fillText(name.toUpperCase(),192,30);
      const data=g.getImageData(32,6,320,24).data;
      const values=new Uint16Array(480);
      for(let y=0;y<24;y++) for(let x=0;x<320;x++)
        values[(y>>2)*80+(x>>2)]+=data[(y*320+x)*4+3];
      labels.push([id,values]);
    }
  }
  labelCache.set(refs,labels);
  return labels;
}

function labelScores(frame,center,refs) {
  const scores=new Map(), labels=labelTemplates(refs);
  if(!labels.length) return [];
  for(let dx=-1;dx<=1;dx++) {
    const values=new Float32Array(480);
    for(let x=0;x<80;x++) {
      const pos=(148*1920+center-40+dx+x)*4+1;
      const bg=(frame[pos-15360]+frame[pos+53760])/2;
      for(let y=0;y<6;y++) values[80*y+x]=Math.max(0,frame[pos+7680*y]-bg);
    }
    for(const [id,label] of labels) {
      const score=correlation(values,label,[]);
      if(score>(scores.get(id)||0)) scores.set(id,score);
    }
  }
  return [...scores].sort((a,b)=>b[1]-a[1]);
}

function tabHero(frame,center,portraits,refs,gridCenter) {
  // A countdown dims the portrait and covers the lower face.
  let red=0;
  for(let y=35;y<69;y+=2) for(let x=Math.round(center)-22;x<center+22;x+=2) {
    const k=(1920*y+x)*4;
    if(frame[k+2]>150 && frame[k+1]<85 && frame[k]<85) red++;
  }
  const countdown=red>12;
  const minimum=countdown ? .72 : .39;
  const scores=new Map();
  const range=countdown ? 6 : 4;
  for(let dx=-range;dx<=range;dx++) for(let y=countdown?-6:0;y<=12;y+=2) for(let width=56;width<=(countdown?74:68);width+=2) {
    const a=portraitFeatures(frame,1920,center+dx-width/2,y,width/14,true);
    // Ignore the digits and their outline. Transparent parts of the reference
    // reveal the scoreboard background, so exclude those from the retry too.
    const mask=a[0].map((value,i)=>countdown
      ? Math.abs((Math.floor(i/10)+2.5)*width/14+y-59)<14 &&
        Math.abs((i%10-4.5)*width/14+dx)<(red>50?19:11)
      : value>520 || a[2][i]>12);
    if(!countdown && mask.filter(Boolean).length>55) mask.fill(false);
    for(const [id,b] of portraits) {
      const luma=correlation(a[0],b[0],mask,b[3]);
      if(luma<.35) continue;
      const score=countdown ? luma : .62*luma+.26*correlation(a[1],b[1],mask,b[3])+.12*correlation(a[2],b[2],mask,b[3]);
      if(score>(scores.get(id)||0)) scores.set(id,score);
    }
  }
  const ranked=[...scores].sort((a,b)=>b[1]-a[1]);
  const best=ranked[0];
  if(refs && best && (best[1]<.70 || best[1]-(ranked[1]?.[1]||0)<.10)) {
    const [label,next]=labelScores(frame,gridCenter,refs);
    if(label && label[1]>=.60 && label[1]-(next?.[1]||0)>.055 &&
       (label[0]===best[0] || (best[1]<.70 && label[1]>=.72) ||
        (countdown && best[1]-(scores.get(label[0])||0)<.07))) return label[0];
  }
  return best && best[1]>=minimum && best[1]-(ranked[1]?.[1]||0)>(countdown ? .085 : .055) ? best[0] : 0;
}

// A translucent scoreboard also shows the map underneath empty slots.
// Require edges on at least three sides before accepting a texture match.
function itemEdges(frame,cx,cy) {
  const origin=(Math.floor(cy)*1920+Math.floor(cx))*4;
  let edges=0, faint=0, total=0;
  for(const normal of [4,-4,7680,-7680]) {
    const tangent=Math.abs(normal)===4 ? 7680 : 4;
    let best=0;
    // Score a straight boundary near the expected 27px square. Cap
    // individual samples so a single bright map detail cannot win.
    for(let d=11;d<=14;d++) {
      let sum=0;
      for(let q=-10;q<=10;q++) {
        const pos=origin+normal*d+tangent*q;
        let delta=0;
        for(let k=0;k<3;k++) delta+=Math.abs(frame[pos+k]-frame[pos+k+2*normal]);
        sum+=Math.min(270,delta);
      }
      best=Math.max(best,sum/63);
    }
    if(best>=7) faint++;
    if(best>=20) edges++;
    total+=best;
  }
  return edges>=3 && total>=104 ? 2 : faint>=3 ? 1 : 0;
}

// Long player labels can push just one column down. Find the strongest
// repeated horizontal boundaries across that player's six item rows.
function gridOffset(frame,center) {
  const scores=[];
  for(let dy=-4;dy<=6;dy++) {
    let score=0;
    for(let row=0;row<6;row++) for(const x of [center-18,center+18]) {
      for(const y of [336+35*row+dy,363+35*row+dy]) {
        const p=(y*1920+x)*4;
        for(let q=-44;q<=44;q+=4) score+=Math.min(70,Math.abs(frame[p+q]-frame[p+q-7680]));
      }
    }
    scores.push(score);
  }
  const peak=Math.max(...scores);
  return peak>6000 && peak>scores[4]*1.4 ? scores.indexOf(peak)-4 : 0;
}

// A scaled HUD may round both columns a few pixels to the left or right.
// Require a strong repeated edge across rows before moving the sample grid.
function horizontalOffset(frame,center,dy) {
  const scores=[];
  for(let dx=-4;dx<=4;dx++) {
    let score=0;
    for(const edge of [-31,-4,4,31]) for(let row=0;row<6;row++) {
      const p=((349+dy+row*35)*1920+center+edge+dx)*4+1;
      for(let y=-10;y<=10;y+=2) {
        const q=p+y*7680;
        score+=Math.min(70,Math.abs(frame[q]-frame[q-4]));
      }
    }
    scores.push(score);
  }
  const peak=Math.max(...scores);
  return peak>3400 && peak>scores[4]*1.6 ? scores.indexOf(peak)-4 : 0;
}

// Integrate each 27px icon into 12x12 bins. Fractional pixel weights
// preserve small strokes and reduce JPEG noise on translucent panels.
const binWeights=Array.from({length:12},(_,i)=>{
  const start=i*2.25,end=start+2.25,weights=[];
  for(let j=Math.floor(start);j<end;j++)
    weights.push([j,(Math.min(end,j+1)-Math.max(start,j))/2.25]);
  return weights;
});

function gridMatch(frame,x,y,templates,activeTemplates,strong,quality) {
  const normal=[],active=[],rgb=new Float32Array(432);
  for(let dy=-1;dy<=1;dy++) for(let dx=-1;dx<=1;dx++) {
    const origin=((Math.round(y-13.5)+dy)*1920+Math.round(x-13.5)+dx)*4;
    let i=0;
    for(const rows of binWeights) for(const cols of binWeights) {
      let r=0,g=0,b=0;
      for(const [v,wy] of rows) for(const [u,wx] of cols) {
        const p=origin+v*7680+u*4,w=wx*wy;
        r+=frame[p+2]*w; g+=frame[p+1]*w; b+=frame[p]*w;
      }
      rgb[i++]=r; rgb[i++]=g; rgb[i++]=b;
    }
    normal.push(itemVector(rgb,3));
    if(activeTemplates.length) active.push(itemVector(rgb,3,8));
  }
  const scores=new Map();
  for(const [pool,features] of [[templates,normal],[activeTemplates,active]]) {
    for(const {key,vector:ref} of pool) {
      if(!ref) continue;
      for(const v of features) {
        if(!v) continue;
        const delta=v.brightness-ref.brightness;
        if(delta>50 || delta< -100) continue;
        let tint=0;
        for(let c=0;c<3;c++) tint=Math.max(tint,Math.abs(v.mean[c]-ref.mean[c]-delta));
        if(tint>50) continue;
        let score=-Math.max(0,tint-15)/100;
        for(let n=0;n<v.length;n++) score+=v[n]*ref[n];
        if(score>(scores.get(key)||0)) scores.set(key,score);
      }
    }
  }
  const [[key,score]=[],[,second=0]=[]]=[...scores].sort((a,b)=>b[1]-a[1]);
  const reliable=score>=.71 && score-second>=.07;
  const distinct=score>=.65 && score-second>=.20;
  if(!strong && score<.85) return null;
  if(!reliable && !distinct) return null;
  if(score<.72 || score-second<.09) quality.review.push(key);
  return key;
}

function tabInventory(frame,center,templates,activeTemplates=[],gridCenter=center,quality={}) {
  quality.clear_grid=true;
  quality.review=[];
  const offset=gridOffset(frame,gridCenter);
  gridCenter+=horizontalOffset(frame,gridCenter,offset);
  const keys=new Set(), rgb=new Uint8Array(432);
  let lastSlot=-1;
  for(let row=0;row<6;row++) for(let col=0;col<2;col++) {
    const cx=center+(col?17.6:-17.6), cy=346.6+row*35.2;
    const alignedX=gridCenter+(col?17.6:-17.6);
    const alignedY=349.5+row*35+offset;
    const grid=itemEdges(frame,alignedX,alignedY), legacy=itemEdges(frame,cx,cy);
    const aligned=grid>=legacy, strong=Math.max(grid,legacy)===2;
    // Two consecutive empty slots before a candidate often indicate scenery.
    // Still accept an exact artwork match in either layout across such a gap.
    const slot=row*2+col, isolated=slot-lastSlot>2;
    if(!isolated && (grid || legacy)) {
      const match=gridMatch(frame,alignedX,alignedY,templates,activeTemplates,strong,quality);
      if(match) {
        if(keys.has(match)) quality.clear_grid=false;
        lastSlot=slot;
        keys.add(match);
        continue;
      }
    }
    // Some dark icons blend into the background. Only accept them
    // without a strong boundary when the artwork closely matches.
    const vectors=[];
    function sample(size,dx,dy,active=false) {
      let i=0;
      for(let y=0;y<12;y++) for(let x=0;x<12;x++) {
        const px=Math.floor((aligned || active?alignedX:cx)+dx+(x-5.5)*size/12-.5);
        const py=Math.floor((aligned || active?alignedY:cy)+dy+(y-5.5)*size/12-.5);
        const pos=(py*1920+px)*4;
        for(let k=2;k>=0;k--) rgb[i++]=(frame[pos+k]+frame[pos+k+4]+frame[pos+k+7680]+frame[pos+k+7684])/4;
      }
      vectors.push(itemVector(rgb,3,active?8:10));
    }
    if(!strong || isolated) {
      for(const [x0,y0,size] of [[alignedX,alignedY,27],[cx,cy,26]]) {
        let i=0;
        for(let y=0;y<12;y++) for(let x=0;x<12;x++) {
          const px=Math.round(x0-size/2)+Math.floor((x+.5)*size/12);
          const py=Math.round(y0-size/2)+Math.floor((y+.5)*size/12);
          const pos=(py*1920+px)*4;
          for(let k=2;k>=0;k--) rgb[i++]=frame[pos+k];
        }
        vectors.push(itemVector(rgb,3));
      }
      if(vectors.some(Boolean)) {
        const exact=identifyItem(vectors,templates,true);
        if(exact?.score>=.90) {
          if(keys.has(exact.key)) quality.clear_grid=false;
          lastSlot=slot;
          keys.add(exact.key);
        }
      }
      continue;
    }
    for(const size of [26,28,30]) for(const dx of [-2,0,2]) for(const dy of [-2,0,2]) sample(size,dx,dy);
    let item=identifyItem(vectors,templates,true);
    if(!item && vectors.some(Boolean)) {
      // Retry only uncertain icons at intermediate offsets.
      for(const size of [26,28,30]) for(const dx of [-1,1]) for(const dy of [-1,1]) sample(size,dx,dy);
      item=identifyItem(vectors,templates,true);
    }
    if(!item && aligned && legacy) {
      // Some HUD scales round the item grid to the portrait pitch.
      vectors.length=0;
      for(const size of [26,28,30]) for(const dx of [-2,0,2]) for(const dy of [-2,0,2])
        sample(size,dx+cx-alignedX,dy+cy-alignedY);
      item=identifyItem(vectors,templates,true);
    }
    if(!item && activeTemplates.length) {
      // The ACTIVE badge obscures the bottom of the art.
      vectors.length=0;
      for(const size of [26,28,30]) for(const dx of [-2,-1,0,1,2]) for(const dy of [-2,-1,0,1,2]) sample(size,dx,dy,true);
      item=identifyItem(vectors,activeTemplates,true);
    }
    if(!item || keys.has(item.key)) quality.clear_grid=false;
    if(item) {
      if(item.score<.77) quality.review.push(item.key);
      lastSlot=slot;
      keys.add(item.key);
    }
  }
  return [...keys];
}

const portraitCache=new WeakMap();
// Only use strong, distinct inventory matches. A shared starter is not a team signal.
function inferOwner(cards,owned) {
  const keys=new Set(owned);
  const scores=cards.map(card=>({card,hits:new Set(card.items.filter(k=>keys.has(k))).size}))
    .sort((a,b)=>b.hits-a.hits);
  const best=scores[0];
  if(!best?.card.hero || best.hits<3 || best.hits<keys.size*.75 ||
     new Set(best.card.items.filter(k=>keys.has(k) && !best.card.review?.includes(k))).size<2 ||
     best.hits-(scores[1]?.hits || 0)<2)
    throw Error("Couldn’t verify your team. Select My hero and rescan, or try Auto after buying more items.");
  return best.card.hero;
}

function hudInventory(ctx,image,templates) {
  const scale=image.height/1080, keys=new Set();
  // Sample just the twelve bottom-left slots, separately from the centred Tab panel.
  for(let i=0;i<12;i++) {
    const x=26+62*(i%6), y=946+62*Math.floor(i/6);
    ctx.drawImage(image,x*scale,y*scale,54*scale,54*scale,0,0,12,12);
    const hit=identifyItem([itemVector(ctx.getImageData(0,0,12,12).data,4)],templates,true);
    if(hit && hit.score>=.78) keys.add(hit.key);
  }
  return [...keys];
}

// The Tab panel has four pale ability circles per player. Test both rims
// against the intervening gaps before interpreting gameplay scenery as items.
function scoreboardVisible(frame) {
  const green=(x,y)=>frame[(1920*y+x)*4+1];
  let columns=0;
  for(const side of [-1,1]) for(let slot=0;slot<6;slot++) {
    const center=960+side*(146+slot*88);
    for(let y=311;y<=324;y++) {
      let matches=0;
      for(const dx of [-28,-9,9,28]) {
        const x=center+dx;
        const top=green(x,y-5), bottom=green(x,y+5);
        const gaps=(green(x-9,y-5)+green(x+9,y-5)+green(x-9,y+5)+green(x+9,y+5))/4;
        if(Math.min(top,bottom)>95 && Math.min(top,bottom)>gaps+30) matches++;
      }
      if(matches===4) return true;
      if(matches>=3) {
        columns++;
        if(columns>=2) return true;
        break;
      }
    }
  }
  return false;
}

function scanTeams(frame,refs,templates,left,hero,owned=[]) {
  let scans=readScoreboard(frame,refs,templates,left), mine=null;
  if(hero) {
    const other=readScoreboard(frame,refs,templates,!left);
    if(hero===-1) hero=inferOwner([...scans,...other],owned);
    const here=scans.find(p=>p.hero===hero), there=other.find(p=>p.hero===hero);
    if(Boolean(here)===Boolean(there)) throw Error("Couldn’t locate your hero reliably. Try another screenshot or choose Manual side.");
    if(here) { left=!left; scans=other; }
    const selfCard=here || there;
    mine={hero, items:selfCard.items, clear_grid:selfCard.clear_grid};
  }
  // Match the two score banners together so an obscured header stays unlabelled.
  function banner(x) {
    let votes=0;
    for(let y=60;y<=72;y+=2) for(let i=x;i<x+44;i+=2) {
      const k=4*(1920*y+i), diff=frame[k+2]-frame[k];
      votes+=diff>55 ? 1 : diff< -55 ? -1 : 0;
    }
    return Math.abs(votes)>78 ? Math.sign(votes) : 0;
  }
  const a=banner(880), b=banner(998);
  const team=a*b===-1 ? Number((left?a:b)<0) : null;
  return {scans,side:left?"left":"right",mine,team};
}

function readScoreboard(frame,refs,templates,left) {
  if(frame.length!==1920*576*4) throw Error("Unexpected scoreboard resolution.");
  const portraits=portraitCache.get(refs) || refs.filter(([,code,name])=>name!=="hero_testhero" && code!=="hero_testhero").flatMap(([id,,,images])=>images.map(raw=>[
    id,portraitFeatures(Uint8Array.from(atob(raw),c=>c.charCodeAt(0)),14,0,0,1,false)
  ]));
  portraitCache.set(refs,portraits);
  const scans=[], seen=new Set();
  const activeTemplates=templates.filter(t=>t.activeVector).map(t=>({...t,vector:t.activeVector}));
  for(let slot=0;slot<6;slot++) {
    const center=960+(left?-1:1)*(146+slot*88.75);
    const gridCenter=960+(left?-1:1)*(146+slot*88);
    const quality={};
    const items=tabInventory(frame,center,templates,activeTemplates,gridCenter,quality);
    if(quality.review.length) quality.clear_grid=false;
    let hero=tabHero(frame,center,portraits,refs,gridCenter);
    if(seen.has(hero)) hero=0;
    if(!hero && !items.length) continue;
    seen.add(hero);
    scans.push({hero,slot:slot+1,items,...quality});
  }
  return scans;
}

let tabEnabled=false, tabGeneration=0;
function stopTabScan() {
  tabGeneration++;
  $("replaceRoster").checked=false;
  if(tabEnabled) $("tabToggle").click();
}

async function setupTabScan() {
  if(!DESKTOP_MODE) return;
  const toggle=$("tabToggle"), status=$("tabStatus"), side=$("tabSide");
  const {core,event}=window.__TAURI__;
  const channel=new BroadcastChannel("counterbuy-tab");
  function report() {
    channel.postMessage(tabEnabled ? status.textContent : "");
  }
  channel.onmessage=report;
  new MutationObserver(report).observe(status,{childList:true});
  let busy=false, worker, rejectPending, queued=false, idleRelease;
  function releaseWorker(error=Error("Scan cancelled.")) {
    clearTimeout(idleRelease);
    worker?.terminate();
    worker=null;
    rejectPending?.(error instanceof Error ? error : Error("Scan cancelled."));
    rejectPending=null;
  }
  $("myHero").onchange=()=>{side.disabled=tabEnabled || !!$("myHero").value;};
  function processFrame(buffer,left) {
    return new Promise((resolve,reject)=>{
      const limit=setTimeout(()=>releaseWorker(Error("Scan timed out. Try another screenshot.")),12000);
      rejectPending=error=>{clearTimeout(limit);reject(error);};
      worker.onmessage=({data})=>{
        clearTimeout(limit);
        rejectPending=null;
        if(data.error) reject(Error(data.error));
        else resolve(data);
      };
      worker.postMessage({buffer,left,hero:Number($("myHero").value)},[buffer]);
    });
  }
  side.onchange=()=>{
    tabGeneration++;
    $("hudSide").value=side.value;
    $("hudSide").dispatchEvent(new Event("change"));
    status.textContent="Enemy side changed. Clear previous observations if switching teams.";
  };
  async function prepare(generation) {
        const [refs,items,playable]=await Promise.all(["hud-templates.json","item-templates.json","abilities/matchups.json"].map(async file=>{
          const resp=await fetch(file);
          if(!resp.ok) throw Error("Missing local templates. Check for updates.");
          return resp.json();
        }));
        if(generation!==tabGeneration || latestLiveSnapshot?.connection_status!=="local_game") throw Error("Scan cancelled.");
        worker=new Worker("inventory.js");
        await new Promise((resolve,reject)=>{
          const limit=setTimeout(()=>releaseWorker(Error("Scanner took too long to start. Try again.")),8000);
          rejectPending=error=>{clearTimeout(limit);reject(error);};
          worker.onmessage=()=>{clearTimeout(limit);rejectPending=null;resolve();};
          worker.onerror=()=>{
            releaseWorker(Error("Scanner stopped. It will restart on the next screenshot."));
          };
          worker.postMessage({refs:refs.filter(([id])=>playable[id]),items});
        });
  }
  async function readBoard(file=null) {
    if((!file && !tabEnabled) || latestLiveSnapshot?.connection_status!=="local_game") return;
    if(busy) { if(!file) queued=true; return; }
    clearTimeout(idleRelease);
    const generation=tabGeneration;
    const started=performance.now();
    const replace=$("replaceRoster").checked;
    $("replaceRoster").checked=false;
    busy=toggle.disabled=$("importBoard").disabled=$("replaceRoster").disabled=true;
    $("myHero").disabled=side.disabled=true;
    try {
      if(!worker) await prepare(generation);
      const data=file ? await file.arrayBuffer() : await core.invoke("read_screenshot");
      if(generation!==tabGeneration) return;
      status.textContent="Checking 72 enemy slots…";
      const board=await processFrame(data instanceof ArrayBuffer ? data : new Uint8Array(data).buffer,side.value==="left");
      status.dataset.duration=String(Math.round(performance.now()-started));
      const {scans}=board;
      board.replace_roster=replace;
      board.watched=!file && tabEnabled;
      const review=board.mine && !board.mine.clear_grid ? ["your inventory"] : [];
      for(const scan of scans) {
        const hero=localHeroes.find(h=>h.id===scan.hero)?.name || "Slot "+scan.slot;
        const names=scan.review.map(key=>shopCatalog.find(t=>t[0]===key)?.[1] || "item");
        if(!scan.hero || !scan.clear_grid)
          review.push(hero+(names.length?" ("+names.join(", ")+")":""));
        scan.review=[...new Set(scan.review)].filter(k=>scan.items.includes(k));
      }
      if(!scans.length) throw Error("No clear scoreboard. Check the enemy side and capture while the items are visible.");
      if(generation!==tabGeneration || latestLiveSnapshot?.connection_status!=="local_game") return;
      const result=await apiFetch("/api/live/scoreboard",{method:"POST",body:JSON.stringify(board)});
      if(generation!==tabGeneration) return;
      if(result.duplicate) {
        status.textContent="Same screenshot · kept your edits. Press Tab + F12 for a new scan.";
        return;
      }
      if(result.confirm_lineup) {
        status.textContent="Possible new match. Take another Tab + F12 screenshot within two minutes to confirm. Previous roster kept.";
        return;
      }
      side.value=board.side;
      const owner=localHeroes.find(h=>h.id===board.mine?.hero);
      const identity=owner ? owner.name+" · enemies "+board.side+" · " : "";
      const total=scans.reduce((count,s)=>count+s.items.length,0);
      const identified=scans.filter(s=>s.hero).length;
      status.textContent=new Date().toLocaleTimeString()+" · "+identity+identified+"/6 enemies · "+total+(total===1?" item":" items")+" matched · "+
        (result.auto_reset?"New match · previous roster cleared":result.updated?"Counters updated":"No new observations")+
        (review.length?" · Review "+review.join(" · "):" · Grid clear");
    } catch(e) { if(generation===tabGeneration) status.textContent=String(e.message||e); }
    finally {
      busy=toggle.disabled=$("importBoard").disabled=$("replaceRoster").disabled=false;
      $("myHero").disabled=false;
      side.disabled=tabEnabled || !!$("myHero").value;
      // Keep only the native directory watcher between infrequent scans.
      if(!tabEnabled || state.performanceMode==="performance") releaseWorker();
      else idleRelease=setTimeout(releaseWorker,45000);
      if(tabEnabled && latestLiveSnapshot?.connection_status!=="local_game") toggle.click();
      if(queued) { queued=false; if(tabEnabled) readBoard(); }
    }
  }
  $("importBoard").onclick=()=>$("boardFile").click();
  $("boardFile").onchange=()=>{
    const file=$("boardFile").files[0];
    $("boardFile").value="";
    if(!file) return;
    if(file.size>24000000 || !["image/jpeg","image/png","image/webp"].includes(file.type)) {
      status.textContent="Choose a JPG, PNG or WebP under 24 MB.";
      return;
    }
    readBoard(file);
  };
  $("tabTools").classList.remove("hidden");
  try { await event.listen("scoreboard-ready",()=>readBoard()); }
  catch { toggle.disabled=true; status.textContent="Watcher unavailable. Import a scoreboard."; return; }
  toggle.onclick=async()=>{
    const next=!tabEnabled, generation=++tabGeneration;
    toggle.disabled=$("importBoard").disabled=true;
    tabEnabled=false;
    try {
      await core.invoke("watch_steam",{enabled:next});
      if(next && generation!==tabGeneration) { await core.invoke("watch_steam",{enabled:false}); return; }
      tabEnabled=next;
      status.textContent=next ? "Ready · Hold Tab and press F12 in Deadlock." : "Steam watcher off.";
    } catch(e) {status.textContent=String(e.message||e);}
    finally {
      if(!tabEnabled) releaseWorker();
      $("myHero").disabled=false;
      side.disabled=tabEnabled || !!$("myHero").value;
      report();
      toggle.disabled=$("importBoard").disabled=false;
      toggle.textContent=tabEnabled ? "Stop watching" : "Watch Steam screenshots";
      toggle.setAttribute("aria-pressed",String(tabEnabled));
    }
  };
}

// Use the same matching functions in a dedicated worker so the UI stays responsive.
// The worker sleeps between requests and is terminated on leaving Tab mode.
if(typeof WorkerGlobalScope!=="undefined" && self instanceof WorkerGlobalScope) {
  importScripts("hud.js");
  let heroes, items, previousScan;
  self.onmessage=async({data})=>{
    if(data.refs) {
      heroes=data.refs;
      // Identical event artwork must remain tied even with an ACTIVE badge.
      const seen=new Set(), shared=new Set();
      for(const [,,raw] of data.items) {
        if(seen.has(raw)) shared.add(raw);
        seen.add(raw);
      }
      items=data.items.map(([key,name,raw,active])=>{
        const pixels=Uint8Array.from(atob(raw),c=>c.charCodeAt(0));
        return {key,name,vector:itemVector(pixels,3),activeVector:active && !shared.has(raw) ? itemVector(pixels,3,8) : null};
      });
      self.postMessage({ready:true});
      return;
    }
    try {
      const image=await createImageBitmap(new Blob([data.buffer]));
      const canvas=new OffscreenCanvas(1920,576);
      const ctx=canvas.getContext("2d",{willReadFrequently:true});
      const inputHeight=image.height;
      let owned;
      try {
        if(image.width<960 || image.height<540) throw Error("Use a full resolution game screenshot.");
        const width=Math.min(image.width,image.height*16/9);
        ctx.imageSmoothingQuality="high";
        if(data.hero===-1) owned=hudInventory(ctx,image,items);
        ctx.drawImage(image,(image.width-width)/2,0,width,width*.3,0,0,1920,576);
      } finally { image.close(); }
      const frame=ctx.getImageData(0,0,1920,576).data;
      if(!scoreboardVisible(frame)) throw Error("Scoreboard not visible. Hold Tab until the items appear, then press F12. Previous roster kept.");
      if(inputHeight!==1080) {
        // Restore contrast only in the label and inventory strips after resampling.
        const amount=inputHeight<900 ? .85 : .55;
        for(const start of [308,1040]) for(const [top,height] of [[144,16],[320,252]]) {
          const width=572, stride=width*4;
          const source=ctx.getImageData(start,top,width,height).data;
          for(let y=1;y<height-1;y++) for(let x=1;x<width-1;x++) {
            const i=(width*y+x)*4, dest=(1920*(top+y)+start+x)*4;
            for(let c=0;c<3;c++) {
              const p=i+c;
              frame[dest+c]=source[p]+amount*(4*source[p]-source[p-4]-source[p+4]-source[p-stride]-source[p+stride]);
            }
          }
        }
      }
      for(let i=0;i<frame.length;i+=4) {
        const r=frame[i]; frame[i]=frame[i+2]; frame[i+2]=r;
      }
      canvas.width=canvas.height=1;
      let frameId;
      // Fingerprint decoded pixels so re-importing a frame cannot confirm a sale.
      if(self.crypto?.subtle) {
        const digest=await self.crypto.subtle.digest("SHA-256",frame);
        frameId=Array.from(new Uint8Array(digest,0,16),v=>v.toString(16).padStart(2,"0")).join("");
      }
      const hudKey=owned?.join("|");
      if(frameId && previousScan?.board.frame_id===frameId && previousScan.hudKey===hudKey &&
         previousScan.left===data.left && previousScan.hero===data.hero) {
        self.postMessage(previousScan.board);
        return;
      }
      const board=scanTeams(frame,heroes,items,data.left,data.hero,owned);
      board.frame_id=frameId;
      previousScan={board,hudKey,left:data.left,hero:data.hero};
      self.postMessage(board);
    } catch(e) { self.postMessage({error:e.message}); }
  };
}
