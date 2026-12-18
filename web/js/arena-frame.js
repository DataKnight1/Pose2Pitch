import {clockOf, frameAt} from './playback.js';
import {matchToClock} from './workspace.js';

/** Check both horizontal coordinates without converting missing measurements to zero. */
export function located(point) {
  return Number.isFinite(point?.x) && Number.isFinite(point?.y);
}

/** Honor period-specific links first. Otherwise start at the first qualifying engagement in provider time. */
export function openingMoment(meta, episodes, params) {
  const period = meta.periods.find(p => p.period === params.period);
  const clock = matchToClock(params.period, params.t, meta.periods);
  if (period && clock != null && clock >= period.clock_start_ms && clock <= period.clock_end_ms) {
    return {clock, player: params.player, linked: true};
  }
  const episode = episodes.find(e => e.pose?.status === 'case_eligible') || episodes[0];
  return {clock: episode?.anchor_clock_ms ?? meta.first_pose_clock_ms ?? meta.min_clock_ms,
    player: params.player ?? episode?.defender?.player_id, linked: false};
}

/** Choose a tracked player with posture if possible, keeping a specific roster selection even when off the pitch. */
export function initialPlayer(meta, frame, selected) {
  if (meta.players.some(p => p.player_id === selected)) return selected;
  const visible = frame.players.filter(located);
  return visible.find(p => frame.poseBuffer?.at(p.player_id, frame.period, frame.timestamp_ms).skeleton)
    ?.player_id ?? visible[0]?.player_id ?? null;
}

/** Blend display coordinates for the same actor only. Never copy a measurement into a missing field. */
function blend(a, b, ratio) {
  if (!located(a) || !located(b)) return a;
  const out = {...a, x: a.x + ratio * (b.x - a.x), y: a.y + ratio * (b.y - a.y)};
  if (Number.isFinite(a.z) && Number.isFinite(b.z)) out.z = a.z + ratio * (b.z - a.z);
  return out;
}

/** Prepare visual coordinates without modifying the source frame used for analysis, detection flags or URLs. */
export function displayFrame(frame, time, frames, playing) {
  if (!playing) return frame;
  const elapsed = time - clockOf(frame);
  if (elapsed < 0 || elapsed >= 100) return frame;
  const poseTime = Math.floor((frame.timestamp_ms + elapsed) / 40) * 40;
  const view = {...frame, pose_timestamp_ms: poseTime};
  const next = frames[frameAt(frames, time) + 1];
  if (!elapsed || next?.period !== frame.period || next.timestamp_ms - frame.timestamp_ms !== 100) return view;
  const after = new Map(next.players.map(p => [p.player_id, p]));
  const players = frame.players.map(p => blend(p, after.get(p.player_id), elapsed / 100));
  const ball = blend(frame.ball, next.ball, elapsed / 100);
  const interpolated = ball !== frame.ball || players.some((p, index) => p !== frame.players[index]);
  return {...view, players, ball, interpolated};
}

/** Return the first or last event strictly beyond this frame, in the requested direction. */
export function adjacentEpisode(episodes, clock, step) {
  return step > 0 ? episodes.find(e => e.anchor_clock_ms > clock)
    : episodes.findLast(e => e.anchor_clock_ms < clock);
}
