/* Potential-risk actions on the playback clock (body_load_v1). Rules on movement, not injury predictions. */

/** How long a limb stays coloured after its action, so a 0.2 s action can be seen. Display only. */
export const HOLD_MS = 900;
const LONGEST_MS = 15000;
const KIND = {hard_braking: 'Hard braking', sharp_cut: 'Sharp cut', sprint: 'Sprint', arm_support: 'Hand to ground'};
const RANK = {elevated: 1, high: 2};

/** Limb in plain words. An unknown side says so instead of guessing. */
export function limbText(action) {
  if (action.kind === 'sprint') return 'both thighs';
  const part = action.kind === 'arm_support' ? 'arm' : 'leg';
  return action.side ? `${action.side} ${part}` : 'both legs marked, side unclear';
}

/** Short label drawn above the player. */
export const loadLabel = action =>
  `${KIND[action.kind]}${action.side && action.kind !== 'sprint' ? `, ${limbText(action)}` : ''}`;

/** Measured reason of the flag, in the units of its rule. */
export function loadReason(action) {
  const value = action.kind === 'sprint' ? `${(action.peak_value * 3.6).toFixed(1)} km/h`
    : action.kind === 'arm_support' ? `hand ${Math.round(Math.max(0, action.peak_value) * 100)} cm above the ground`
    : `${action.peak_value.toFixed(1)} m/s² at ${(action.speed_mps * 3.6).toFixed(0)} km/h`;
  const knee = action.knee_flexion_deg == null ? ''
    : `, knee bent ${Math.round(action.knee_flexion_deg)}°${action.shallow_knee ? ' (nearly straight)' : ''}`;
  return value + knee;
}

/** Index of the first action starting after a clock. Actions arrive sorted by start. */
export function firstAfter(actions, clock) {
  let low = 0, high = actions.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (actions[middle].start_clock_ms <= clock) low = middle + 1;
    else high = middle;
  }
  return low;
}

/** Strongest action per player at this clock, ready for Match3D: level, limbs and label. */
export function activeLoads(actions, clock) {
  const active = new Map();
  for (let i = firstAfter(actions, clock) - 1; i >= 0 && clock - actions[i].start_clock_ms < LONGEST_MS; i--) {
    const action = actions[i];
    if (clock >= action.end_clock_ms + HOLD_MS) continue;
    const other = active.get(action.player_id);
    if (other && RANK[other.level] >= RANK[action.level]) continue;
    active.set(action.player_id,
      {level: action.level, limbs: action.limbs, label: loadLabel(action), action});
  }
  return active;
}

/** Flags per player up to this clock, most high-level actions first. */
export function loadRanking(actions, clock) {
  const players = new Map();
  for (const action of actions.slice(0, firstAfter(actions, clock))) {
    const row = players.get(action.player_id) || {player_id: action.player_id, high: 0, total: 0};
    row.total++;
    row.high += Number(action.level === 'high');
    players.set(action.player_id, row);
  }
  return [...players.values()].sort((a, b) => b.high - a.high || b.total - a.total || a.player_id - b.player_id);
}
