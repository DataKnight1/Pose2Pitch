import {PoseBuffer} from './pose-buffer.js';

/** Fetch JSON; on a non-OK response throw an Error with the API detail message, else the HTTP status text. */
export async function getJSON(url, options = {}) {
  if (window.posePackage) return window.posePackage.request(url, options);
  const response = await fetch(url, {...options, headers: {Accept: 'application/json', ...options.headers}});
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try { const body = await response.json(); detail = body.detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return response.json();
}

/** "&period=N" query suffix, or an empty string when period is null (docs/architecture.md). */
const periodParam = period => (period == null ? '' : `&period=${Number(period)}`);

export const api = {
  health: () => getJSON('/api/health'),
  matches: () => getJSON('/api/matches'),
  meta: (matchId) => getJSON(`/api/matches/${matchId}/meta`),
  trackingWindow: (matchId, startMs, durationMs) => getJSON(
    `/api/matches/${matchId}/segment?start_ms=${startMs}&duration_ms=${durationMs}&timebase=playback`
  ),
  matchEvents: (matchId, params) => getJSON(`/api/matches/${matchId}/events?${new URLSearchParams(params)}`),
  segment: async (matchId, startMs, durationMs=30000, options={}) => {
    const segment = await getJSON(`/api/matches/${matchId}/segment?start_ms=${Math.max(0, Math.round(startMs))}&duration_ms=${Math.round(durationMs)}&include_pose=true&timebase=playback`, options);
    if (segment.pose_schema_version !== '1') throw new Error('Server update required. Restart Pose2Pitch to load team posture data.');
    const buffer = new PoseBuffer(segment.pose_samples);
    for (const frame of segment.frames) frame.poseBuffer = buffer;
    delete segment.pose_samples;
    return segment;
  },
  // One page (docs/api.md): pitch surfaces, body load and the live ledger all run on the playback clock.
  threatSurface: () => getJSON('/api/threat-surface'),
  pitchControl: (matchId, startMs, durationMs, options={}) => getJSON(
    `/api/matches/${matchId}/pitch-control?start_clock_ms=${Math.round(startMs)}&duration_ms=${durationMs}`, options),
  bodyLoad: (matchId) => getJSON(`/api/matches/${matchId}/body-load`),
  liveMatch: (matchId) => getJSON(`/api/matches/${matchId}/live`),
  passes: (matchId) => getJSON(`/api/matches/${matchId}/passes`),
  models: () => getJSON('/api/models'),
  duelClusters: (matchId) => getJSON(`/api/matches/${matchId}/duel-clusters`),
  // Match-clock time is ambiguous across periods (docs/architecture.md): always send the period.
  playerSnapshot: (matchId, playerId, timestampMs, period) => getJSON(`/api/matches/${matchId}/players/${playerId}/snapshot?timestamp_ms=${Math.max(0, Math.round(timestampMs))}${periodParam(period)}`),
  playerTimeline: (matchId, playerId, centerMs, windowMs=30000, period) => getJSON(`/api/matches/${matchId}/players/${playerId}/timeline?center_ms=${Math.max(0, Math.round(centerMs))}&window_ms=${windowMs}${periodParam(period)}`),
  context: (matchId, timestampMs, period) => getJSON(`/api/matches/${matchId}/context?timestamp_ms=${Math.max(0, Math.round(timestampMs))}${periodParam(period)}`),
  performanceReview: (matchId) => getJSON(`/api/matches/${matchId}/performance-review`),
  analysis: (kind, matchId, playerId, timestampMs, period) => getJSON(`/api/matches/${matchId}/players/${playerId}/${kind}?timestamp_ms=${Math.max(0, Math.round(timestampMs))}${periodParam(period)}`),
  space: (matchId, timestampMs, period) => getJSON(`/api/matches/${matchId}/space?timestamp_ms=${Math.max(0, Math.round(timestampMs))}${periodParam(period)}`),
  provenance: () => getJSON('/api/provenance'),
  report: (matchId) => getJSON(`/api/matches/${matchId}/report`),
  // Insight-first experience (docs/user-guide.md): one precomputed bundle per episode.
  insights: () => getJSON('/api/insights'),
  episodes: (matchId) => getJSON(`/api/matches/${matchId}/episodes`),
  episode: (matchId, episodeId) => getJSON(`/api/matches/${matchId}/episodes/${encodeURIComponent(episodeId)}`),
  episodePose: (matchId, episodeId, playerId) => getJSON(`/api/matches/${matchId}/episodes/${encodeURIComponent(episodeId)}/pose?player_id=${Number(playerId)}`),
};
