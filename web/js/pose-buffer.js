/** True when value is a finite number (rejects null, NaN and infinities). */
const finite = value => typeof value === 'number' && Number.isFinite(value);
/** True when point is an array whose first three entries (x, y, z in metres) are finite numbers. */
const valid = point => Array.isArray(point) && point.length >= 3 && point.slice(0, 3).every(finite);
/** Returns a fresh 'missing' result: null skeleton, pose and ages, and no sample times. */
const missing = () => ({skeleton: null, pose: null, pose_status: 'missing', pose_age_ms: null,
  skeleton_age_ms: null, skeleton_timestamp_ms: null, sample_times_ms: []});

/** Display-only alignment v1. Analytics always come from a measured sample. */
export class PoseBuffer {
  /** Indexes samples by period and player id, skipping any without a finite timestamp_ms; each list is time-sorted. */
  constructor(samples = []) {
    this.players = new Map();
    for (const sample of samples) {
      if (!finite(sample.timestamp_ms) || sample.player_id == null || sample.period == null) continue;
      const key = `${sample.period}:${sample.player_id}`;
      if (!this.players.has(key)) this.players.set(key, []);
      this.players.get(key).push(sample);
    }
    for (const samples of this.players.values()) samples.sort((a, b) => a.timestamp_ms - b.timestamp_ms);
  }

  /**
   * Display pose for a player at a period clock time (ms): a linear blend of the bracketing samples when they are at
   * most 240 ms apart ('interpolated'), else the nearest sample within 120 ms ('measured' if exact, else 'nearest'),
   * else a missing result. Only joints valid in both samples are blended; confidence takes the min, error the max.
   */
  at(playerId, period, time) {
    const samples = this.players.get(`${period}:${playerId}`);
    if (!samples?.length || !finite(time)) return missing();
    let low = 0, high = samples.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (samples[mid].timestamp_ms < time) low = mid + 1;
      else high = mid;
    }
    const before = samples[low - 1], after = samples[low];
    const nearest = !before ? after : !after ? before :
      time - before.timestamp_ms <= after.timestamp_ms - time ? before : after;
    const age = Math.abs(time - nearest.timestamp_ms);
    const blend = before && after && age > 0 && after.timestamp_ms - before.timestamp_ms <= 240;
    if (!blend && age > 120) return missing();
    let skeleton = {}, pose = {...nearest.pose};
    if (blend) {
      const t = (time - before.timestamp_ms) / (after.timestamp_ms - before.timestamp_ms);
      for (const [name, a] of Object.entries(before.skeleton || {})) {
        const b = after.skeleton?.[name];
        if (valid(a) && valid(b)) skeleton[name] = a.map((v, i) => v + (b[i] - v) * t);
      }
      for (const [field, combine] of [['pose_confidence', Math.min], ['avg_error_cm', Math.max]]) {
        const a = before.pose?.[field], b = after.pose?.[field];
        pose[field] = finite(a) && finite(b) ? combine(a, b) : null;
      }
    } else {
      skeleton = Object.fromEntries(Object.entries(nearest.skeleton || {}).filter(([, p]) => valid(p)));
    }
    return {skeleton, pose, pose_age_ms: age, skeleton_age_ms: age,
      skeleton_timestamp_ms: nearest.timestamp_ms,
      pose_status: !Object.keys(skeleton).length ? 'missing' : blend ? 'interpolated' : age ? 'nearest' : 'measured',
      sample_times_ms: blend ? [before.timestamp_ms, after.timestamp_ms] : [nearest.timestamp_ms]};
  }
}
