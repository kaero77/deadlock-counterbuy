// Compare a single 960 x 70 strip to the local hero cards. No background capture.
function matchHud(pixels, references, left = false) {
  if (pixels.length !== 960 * 70 * 4) throw Error("Invalid HUD size.");
  const luma = new Float32Array(960 * 70);
  for (let i = 0; i < luma.length; i++) {
    const j = i * 4;
    luma[i] = (pixels[j] + 2 * pixels[j+1] + pixels[j+2]) / 4;
  }
  const points = [];
  for (let y = 2; y < 17; y++) {
    for (let x = 2; x < 12; x++) points.push([x, y]);
  }
  const samples = new Float32Array(points.length);
  function normalize(a) {
    let sum = 0, norm = 0;
    for (let i = 0; i < a.length; i++) sum += a[i];
    for (let i = 0; i < a.length; i++) {
      a[i] -= sum / a.length;
      norm += a[i] * a[i];
    }
    if (norm < a.length * 100) return false;
    const factor = 1 / Math.sqrt(norm);
    for (let i = 0; i < a.length; i++) a[i] *= factor;
    return true;
  }
  const templates = [];
  for (const [id, code, name, images] of references) {
    for (const image of images) {
      const raw = atob(image);
      const values = Float32Array.from(points, ([x,y]) => {
        const i = (14*y+x)*4;
        return (raw.charCodeAt(i)+2*raw.charCodeAt(i+1)+raw.charCodeAt(i+2))/4;
      });
      if (normalize(values)) templates.push({id, code, name, values});
    }
  }
  const candidates = [];
  for (const width of [28, 30, 32, 34, 36]) {
    const height = Math.round(width * 19 / 14);
    const offsets = points.map(([x,y]) => Math.floor((y+.5)*height/19)*960 + Math.floor((x+.5)*width/14));
    for (let y = 0; y <= 8; y += 1) {
      for (let x = left ? 160 : 526; x + width <= (left ? 434 : 800); x += 1) {
        const start = y*960+x;
        for (let i = 0; i < samples.length; i++) samples[i] = luma[start+offsets[i]];
        if (!normalize(samples)) continue;
        const center = left ? 960 - x - width/2 : x + width/2;
        const slot = Math.round((center - 551)/44.5);
        const aligned = slot >= 0 && slot < 6 && Math.abs(center - 551 - slot*44.5) < 5;
        let best = aligned ? .67 : .755, winner = null;
        for (const t of templates) {
          let distance = 0;
          for (let i = 0; i < samples.length; i++) {
            const d = samples[i] - t.values[i];
            distance += d*d;
            if (distance > .66) break;
          }
          const score = 1 - distance/2;
          if (score > best) { best = score; winner = t; }
        }
        if (winner) candidates.push({id:winner.id, name:winner.name, code:winner.code, x:x+width/2, width, score:best});
      }
    }
  }
  const chosen = [];
  for (const c of candidates.sort((a,b) => b.score-a.score)) {
    if (chosen.some(p => p.id === c.id || Math.abs(p.x-c.x) < .75*Math.max(p.width,c.width))) continue;
    if (candidates.some(p => p.id !== c.id && Math.abs(p.x-c.x) < c.width*.35 && p.score > c.score-.035)) continue;
    chosen.push(c);
    if (chosen.length === 6) break;
  }
  return chosen.sort((a,b) => a.x-b.x);
}

function setupHud() {
  const scan = $("scanHud"), file = $("hudFile"), status = $("hudStatus"), results = $("hudResults");
  const accept = $("hudAccept");
  if (DESKTOP_MODE) scan.classList.remove("hidden");
  async function read(getPixels) {
    scan.disabled = file.disabled = $("hudSide").disabled = true;
    results.replaceChildren();
    accept.disabled = true;
    try {
      const pixels = await getPixels();
      status.textContent = "Checking portraits locally...";
      const refs = await (await fetch("hud-templates.json")).json();
      const matches = matchHud(pixels, refs, $("hudSide").value === "left");
      if (!matches.length) {
        status.textContent = "No clear portraits. Try a full game screenshot with the HUD visible, or use Live Draft.";
        return;
      }
      if (!state.catalogTask) state.catalogTask = loadCatalog().catch(error => {
        state.catalogTask = null;
        throw error;
      });
      await state.catalogTask;
      const local = latestLiveSnapshot?.connection_status === "local_game";
      accept.textContent = local ? "Use checked enemies in My Game" : "Use checked heroes in Live Draft";
      for (const hero of matches) {
        const known = state.heroes.find(h => h.external_id === hero.id || h.name === hero.name);
        const label = document.createElement("label");
        label.innerHTML = '<input type="checkbox">' + portrait(hero.id, hero.name) + esc(hero.name);
        const box = label.querySelector("input");
        box.dataset.heroId = hero.id;
        box.disabled = !known;
        box.checked = Boolean(known);
        box.value = known?.class_name || "";
        if (!known || !Object.keys(known.threat_tags || {}).length) {
          label.append(" (no threat profile)");
          box.disabled = !local;
          box.checked = local;
        }
        results.append(label);
      }
      accept.disabled = !results.querySelector("input:checked");
      status.textContent = local ? "Confirm the enemy team. Unchecked heroes will be removed." : accept.disabled ? "No scored heroes found. Use Live Draft to enter enemy items." :
        "Review possible enemies. Uncheck mistakes. Applying replaces draft heroes and clears old items.";
    } catch (err) { status.textContent = String(err.message || err); }
    finally { scan.disabled = file.disabled = $("hudSide").disabled = false; }
  }
  scan.addEventListener("click", () => read(async () => {
    status.textContent = "Switch to Deadlock now. One top-bar scan in 5 seconds.";
    await new Promise(resolve => setTimeout(resolve, 5000));
    return new Uint8Array(await window.__TAURI__.core.invoke("scan_hud"));
  }));
  file.addEventListener("change", () => {
    const image = file.files[0];
    if (!image) return;
    file.value = "";
    read(async () => {
      if (image.size > 24000000 || !["image/jpeg","image/png","image/webp"].includes(image.type))
        throw Error("Choose a PNG, JPG or WebP under 24 MB.");
      const bitmap = await createImageBitmap(image);
      const canvas = document.createElement("canvas");
      canvas.width = 960; canvas.height = 70;
      const ctx = canvas.getContext("2d");
      const w = Math.min(bitmap.width, bitmap.height*16/9);
      ctx.drawImage(bitmap, (bitmap.width-w)/2, 0, w, w*70/960, 0, 0, 960, 70);
      bitmap.close();
      return ctx.getImageData(0,0,960,70).data;
    });
  });
  $("hudSide").addEventListener("change", () => {
    results.replaceChildren();
    accept.disabled = true;
    status.textContent = "Scan again for the selected side.";
  });
  accept.addEventListener("click", async () => {
    if (latestLiveSnapshot?.connection_status === "local_game") {
      const roster = [...results.querySelectorAll("input:checked")].map(box => Number(box.dataset.heroId));
      if (!roster.length) return;
      try {
        await apiFetch("/api/live/observe", {method:"POST", body:JSON.stringify({roster})});
        status.textContent = "Enemies applied to My Game.";
      } catch (error) { status.textContent = error.message; }
      return;
    }
    const keys = [...results.querySelectorAll("input:checked")].map(box => box.value);
    if (!keys.length) return;
    state.draftHeroes = new Set(keys);
    state.draftItems.clear();
    $("draftHeroSearch").value = "";
    $("draftBuildFocus").value = $("liveFocus").value;
    switchTab("draft");
    renderDraftPickers();
    runDraftAnalysis();
  });
}
