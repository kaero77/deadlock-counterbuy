// Compare the center of each visible icon, ignoring borders and tier trim.
function itemVector(rgb, stride) {
  const v = new Float32Array(300);
  const mean = [0, 0, 0];
  let n = 0, energy = 0;
  for (let y=1; y<11; y++) for (let x=1; x<11; x++) {
    for (let c=0; c<3; c++) {
      const value = rgb[(12*y+x)*stride+c];
      v[n++] = value;
      mean[c] += value/100;
    }
  }
  for (let i=0; i<v.length; i++) {
    v[i] -= mean[i%3];
    energy += v[i] * v[i];
  }
  if (energy < 300*14*14) return null;
  const length = Math.sqrt(energy);
  const feature = v.map(value => value/length);
  feature.mean = mean;
  return feature;
}

function identifyItem(features, templates) {
  const ranked = [];
  for (const t of templates) {
    if (!t.vector) continue;
    let best = 0;
    for (const v of features) {
      if (!v) continue;
      // Reject locks, empty backgrounds and differently colored lookalikes.
      if (v.mean.some((level,c) => Math.abs(level - t.vector.mean[c]) > 29)) continue;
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
function renderLocalControls(local, snapshot) {
  $("localTools").classList.toggle("hidden", !local);
  $("localStart").classList.toggle("hidden",local);
  $("localExit").classList.toggle("hidden",!local);
  for (const id of ["broadcastControls","autoHelp","publicParty"]) $(id).classList.toggle("hidden",local);
  $("localLabel").textContent = local ? "My Game active · public tracking off" : "Local only · No spectator needed";
  if (!local && previousLocal) $("discardImage").click();
  if (local !== previousLocal) {
    $("hudResults").replaceChildren();
    $("hudAccept").disabled = true;
  }
  previousLocal = local;
  if (!local) return;
  const dropdown = $("observedHero");
  const saved = dropdown.value;
  dropdown.replaceChildren(new Option("Unassigned items","0"));
  for (const p of snapshot.players || []) {
    if (p.hero_id) dropdown.add(new Option(p.hero_name, String(p.hero_id)));
  }
  if (localHeroes.length) {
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
}

function setupInventory() {
  const status = $("itemStatus"), preview = $("itemPreview"), canvas = $("itemCanvas");
  const scan = $("scanItems"), file = $("itemImage"), apply = $("applyItems"), matches = $("itemMatches");
  const ctx = canvas.getContext("2d");
  const source = document.createElement("canvas");
  const image = source.getContext("2d");
  const tile = document.createElement("canvas");
  tile.width = tile.height = 12;
  const t = tile.getContext("2d", {willReadFrequently:true});
  t.imageSmoothingQuality = "high";
  let start, box, templates, lastArea, version = 0;
  if (DESKTOP_MODE) scan.classList.remove("hidden");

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
    scan.disabled = file.disabled = false;
    status.textContent = "No image retained. Scan again to update purchases.";
  }
  $("discardImage").onclick = discard;
  async function read(load) {
    discard();
    const request = version;
    scan.disabled = file.disabled = true;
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
    finally { if (version === request) scan.disabled = file.disabled = false; }
  }
  scan.onclick = () => read(async request => {
    status.textContent = "Switch to Deadlock. Show the enemy inventory in 5 seconds.";
    await new Promise(resolve => setTimeout(resolve,5000));
    if (request !== version || !previousLocal) return;
    const data = await window.__TAURI__.core.invoke("scan_hud",{inventory:true});
    const pixels = new Uint8ClampedArray(data);
    for (let i=0;i<pixels.length;i+=4) {
      const b = pixels[i];
      pixels[i] = pixels[i+2]; pixels[i+2] = b; pixels[i+3] = 255;
    }
    return new ImageData(pixels,1280,720);
  });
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
  apply.onclick = () => {
    const items = [...matches.querySelectorAll("input:checked")].map(c=>c.value);
    if (items.length) send({hero:Number($("observedHero").value),items});
  };
  $("addObserved").onclick = () => {
    const hero = Number($("observedHero").value);
    if (!hero) { status.textContent = "Choose an enemy hero first."; return; }
    if (latestLiveSnapshot.players.some(p => p.hero_id === hero)) return;
    send({hero, items:[]});
  };
  $("clearEnemy").onclick = () => {
    const hero = Number($("observedHero").value);
    if (latestLiveSnapshot.players.some(p => p.hero_id === hero)) send({hero, items:[]});
  };
  $("localClear").onclick = () => { lastArea = null; send({roster:[]}); };
}
