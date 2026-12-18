/* Hash routes (docs/user-guide.md). Pure functions; no DOM access. */
export const STUDIO_STEPS = ['observe', 'understand', 'compare', 'explain', 'evidence'];
export const ARENA_CAMERAS = ['chase', 'player', 'broadcast', 'map'];
export const LAB_SECTIONS = ['replay', 'tracking', 'events', 'demand', 'models'];

/** Read a safe integer from a URL parameter, preserving a valid zero. */
export function readMoment(value) {
  return /^-?\d+$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
}

/** Decode a path segment without letting an invalid escape disable navigation. */
function decodeSegment(value) {
  try { return decodeURIComponent(value); } catch (_) { return value; }
}

/** Parse a location hash: studio match/episode/step, lab section with validated params, else insights. */
export function parseRoute(hash = '') {
  const raw = String(hash).replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  const parts = path.split('/').filter(Boolean).map(decodeSegment);
  const params = Object.fromEntries(new URLSearchParams(query));
  const view = parts[0];
  if (view === 'twin' || view === 'data') return {view, params: {
    match: readMoment(params.match), period: readMoment(params.period), t: readMoment(params.t),
    player: readMoment(params.player), target: readMoment(params.target), horizon: readMoment(params.horizon),
    from: params.from || null, layer: params.layer || null, step: params.step || null,
    mode: params.mode || null,
  }};
  if (view === 'arena') return {view, params: {
    match: readMoment(params.match), period: readMoment(params.period), t: readMoment(params.t),
    player: readMoment(params.player), camera: ARENA_CAMERAS.includes(params.camera) ? params.camera : null,
    layer: ['threat', 'space'].includes(params.layer) ? params.layer : null, relief: params.relief === '1' ? 1 : null,
  }};
  if (view === 'studio') {
    const matchId = Number(parts[1]);
    return {view: 'studio', matchId: Number.isInteger(matchId) && matchId > 0 ? matchId : null,
      episodeId: parts[2] || null, step: STUDIO_STEPS.includes(parts[3]) ? parts[3] : null, params};
  }
  if (view === 'lab') {
    const section = parts[1] === 'readers' ? 'tracking' : parts[1];
    return {view: 'lab', section: LAB_SECTIONS.includes(section) ? section : 'replay', params: {
      match: params.match && /^\d+$/.test(params.match) ? Number(params.match) : null,
      clock: params.clock && /^-?\d+$/.test(params.clock) ? Number(params.clock) : null,
      player: params.player && /^\d+$/.test(params.player) ? Number(params.player) : null,
      from: params.from || null,
      ...(params.twin === '1' ? {
        twin: '1', period: readMoment(params.period), horizon: readMoment(params.horizon),
        target: readMoment(params.target),
      } : {}),
      at: params.at ? String(params.at).slice(0, 24) : null,
      ...(readMoment(params.t) != null ? {t: readMoment(params.t)} : {}),
      ...(STUDIO_STEPS.includes(params.step) ? {step: params.step} : {}),
    }};
  }
  if (view === 'findings') return {view, params};
  return {view: 'insights', params};
}

/** Build a Lab route with match, time, player and any original Studio context. */
export function labHash(section, params) {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value != null && value !== ''));
  return `#/lab/${section}${query.toString() ? `?${query}` : ''}`;
}

/** Match, period, playhead and focal selection shared by Defensive Twin and Data Explorer. */
export function twinHash(view, params = {}) {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value != null && value !== ''));
  return `#/${view}${query.size ? `?${query}` : ''}`;
}

/** Match Arena at an exact source sample, player and camera. */
export function arenaHash(params = {}) {
  return twinHash('arena', params);
}

/** Match Studio hash for an episode, optionally including the analysis step and its period-local playhead. */
export function studioHash(matchId, episodeId, step, timestamp = null) {
  const path = `#/studio/${matchId}/${encodeURIComponent(episodeId)}${step ? `/${step}` : ''}`;
  return timestamp == null ? path : `${path}?t=${Math.round(timestamp)}`;
}
