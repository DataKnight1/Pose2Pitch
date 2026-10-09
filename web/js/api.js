import {PoseBuffer} from './pose-buffer.js';

export async function getJSON(url, options = {}) {
  const response = await fetch(url, {...options, headers: {'Accept': 'application/json'}});
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try { const body = await response.json(); detail = body.detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return response.json();
}

export const api = {
  health: () => getJSON('/api/health'),
  matches: () => getJSON('/api/matches'),
  meta: (matchId) => getJSON(`/api/matches/${matchId}/meta`),
  segment: async (matchId, startMs, durationMs=30000, options={}) => {
    const segment = await getJSON(`/api/matches/${matchId}/segment?start_ms=${Math.max(0, Math.round(startMs))}&duration_ms=${Math.round(durationMs)}&include_pose=true`, options);
    if (segment.pose_schema_version !== '1') throw new Error('Server update required. Restart Defensive Twin to load team posture data.');
    const buffer = new PoseBuffer(segment.pose_samples);
    for (const frame of segment.frames) frame.poseBuffer = buffer;
    delete segment.pose_samples;
    return segment;
  },
  playerSnapshot: (matchId, playerId, timestampMs) => getJSON(`/api/matches/${matchId}/players/${playerId}/snapshot?timestamp_ms=${Math.max(0, Math.round(timestampMs))}`),
  playerTimeline: (matchId, playerId, centerMs, windowMs=30000) => getJSON(`/api/matches/${matchId}/players/${playerId}/timeline?center_ms=${Math.max(0, Math.round(centerMs))}&window_ms=${windowMs}`),
  context: (matchId, timestampMs) => getJSON(`/api/matches/${matchId}/context?timestamp_ms=${Math.max(0, Math.round(timestampMs))}`),
  performanceReview: (matchId) => getJSON(`/api/matches/${matchId}/performance-review`)
};
