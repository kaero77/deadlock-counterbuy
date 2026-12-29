// A fresh connection starts with a full snapshot. Subsequent frames can
// replace individual players without repeating both rosters and analysis.
function mergeLiveFrame(previous, frame) {
  if (!frame.delta) return frame;
  const next = { ...previous, ...frame.delta };
  if (frame.changes) {
    const changed = new Map(frame.changes.map(player => [player.account_id, player]));
    next.players = next.players.map(player => changed.get(player.account_id) || player);
  }
  next.enemy_players = next.players.filter(player => player.team === next.enemy_team);
  return next;
}

function syncMatchField(input, snapshot, focused) {
  if (focused || input.dataset.editing || !snapshot.match_id || (snapshot.stale && !snapshot.local_log)) return;
  input.value = String(snapshot.match_id);
}

// Record only observed values and changes. No player names, account IDs or screen data.
function createStatLog(matchId, limit = 8 * 1024 * 1024) {
  const slots = new Map();
  const previous = new Map();
  const lines = [];
  let bytes = 0;
  return { matchId, lines, append(players) {
    const changes = [];
    for (const p of players) {
      if (!slots.has(p.account_id)) slots.set(p.account_id, slots.size + 1);
      const slot = slots.get(p.account_id);
      const before = previous.get(slot) || {};
      const delta = { slot };
      for (const key of ["team", "hero_id", "hero_name", "level", "kills", "deaths", "assists",
        "souls", "wallet", "hero_damage", "hero_healing", "health", "max_health",
        "ultimate_trained", "ultimate_ready"]) {
        if (key in p && before[key] !== p[key]) delta[key] = p[key];
      }
      if (p.active_items) {
        const items = p.active_items.map(item => item.name);
        if (JSON.stringify(items) !== JSON.stringify(before.items)) delta.items = items;
      }
      if (Object.keys(delta).length > 1) {
        changes.push(delta);
        previous.set(slot, { ...before, ...delta });
      }
    }
    if (!changes.length) return true;
    const line = JSON.stringify({ match_id: matchId, observed_at: new Date().toISOString(), changes }) + "\n";
    bytes += new TextEncoder().encode(line).length;
    if (bytes > limit) return false;
    lines.push(line);
    return true;
  }};
}

// The window and overlay share a plan. Wallet edits never rerun the engine.
function purchasePlan(snapshot, stage, wallet) {
  if(snapshot.stale || snapshot.connection_status!=="local_game") return {};
  const phase=snapshot.analysis?.coach?.options?.[stage] || [];
  const ranked=snapshot.prices || [];
  const full=snapshot.local_context?.owned?.length>=12;
  const fits=item=>!full || item.credit>0;
  const possible=phase.find(fits) || ranked.find(fits);
  const goal=possible || phase[0] || ranked[0];
  const needsSlot=!!goal && !possible;
  const budget=Number.isInteger(wallet) && wallet>=0 && wallet<=1000000;
  const affordable=item=>fits(item) && item.cost>0 && item.cost<=wallet;
  const now=budget ? phase.find(affordable) || ranked.find(affordable) : null;
  const primary=now || goal;
  const save=budget && goal?.cost>wallet ? goal.cost-wallet : 0;
  const reason=primary?.reasons?.[0];
  const detail=reason ? reason.hero+" · "+reason.ability :
    snapshot.analysis?.recommendations?.find(r=>r.class_name===primary?.class_name)?.countered_heroes?.join(", ");
  return {goal,now,primary,save,detail,needsSlot};
}
