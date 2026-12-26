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
