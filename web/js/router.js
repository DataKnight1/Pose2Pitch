/* Hash routes (spec 32 section 1). Pure functions; no DOM access. */
export const STUDIO_STEPS = ['observe', 'understand', 'compare', 'explain', 'evidence'];
export const LAB_SECTIONS = ['replay', 'demand', 'readers', 'models'];

/** Parse a location hash: studio match/episode/step, lab section with validated params, else insights. */
export function parseRoute(hash = '') {
  const raw = String(hash).replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
  const params = Object.fromEntries(new URLSearchParams(query));
  const view = parts[0];
  if (view === 'studio') {
    const matchId = Number(parts[1]);
    return {view: 'studio', matchId: Number.isInteger(matchId) && matchId > 0 ? matchId : null,
      episodeId: parts[2] || null, step: STUDIO_STEPS.includes(parts[3]) ? parts[3] : null, params};
  }
  if (view === 'lab') {
    return {view: 'lab', section: LAB_SECTIONS.includes(parts[1]) ? parts[1] : 'replay', params: {
      match: params.match && /^\d+$/.test(params.match) ? Number(params.match) : null,
      clock: params.clock && /^-?\d+$/.test(params.clock) ? Number(params.clock) : null,
      player: params.player && /^\d+$/.test(params.player) ? Number(params.player) : null,
      from: params.from || null,
      at: params.at ? String(params.at).slice(0, 24) : null,
    }};
  }
  return {view: 'insights', params};
}

/** Match Studio hash for an episode, with an optional step segment. */
export function studioHash(matchId, episodeId, step) {
  return `#/studio/${matchId}/${encodeURIComponent(episodeId)}${step ? `/${step}` : ''}`;
}
