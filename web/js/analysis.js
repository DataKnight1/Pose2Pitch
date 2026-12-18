/* On-demand moment analysis. Requests are made only when the analyst asks,
   never per animation frame. Every view states its model version, status and
   limitations; unavailable evidence is shown as such, never drawn as a guess. */
import {escapeHtml} from './workspace.js';

const LAYERS = ['reach', 'space', 'vision', 'options'];

/** Size the canvas backing store to its CSS box × devicePixelRatio; returns the 2D context and CSS size. */
function prep(canvas) {
  const dpr = window.devicePixelRatio || 1, r = canvas.getBoundingClientRect();
  canvas.width = Math.max(1, Math.round(r.width * dpr));
  canvas.height = Math.max(1, Math.round(r.height * dpr));
  const c = canvas.getContext('2d');
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  return {c, w: r.width, h: r.height};
}

/** Fit a pitch (m, centred) into w × h px with padding; returns scale and p(x, y) -> px, +y up (docs/user-guide.md). */
export function projection(w, h, length = 105, width = 68, pad = 10) {
  const scale = Math.min((w - 2 * pad) / length, (h - 2 * pad) / width);
  return {scale, p: (x, y) => [w / 2 + x * scale, h / 2 - y * scale]};
}

/** Fill the pitch and draw its outline, halfway line and centre circle; returns the projection (default 105 × 68 m). */
function drawPitch(c, w, h, meta) {
  const L = Number(meta?.pitch_length) || 105, W = Number(meta?.pitch_width) || 68;
  const {scale, p} = projection(w, h, L, W);
  c.fillStyle = '#0a2a1d'; c.fillRect(0, 0, w, h);
  c.strokeStyle = 'rgba(230,245,237,0.55)'; c.lineWidth = 1;
  const [x0, y0] = p(-L / 2, W / 2);  // top-left corner
  c.strokeRect(x0, y0, L * scale, W * scale);
  c.beginPath(); c.moveTo(...p(0, -W / 2)); c.lineTo(...p(0, W / 2)); c.stroke();
  c.beginPath(); c.arc(...p(0, 0), 9.15 * scale, 0, Math.PI * 2); c.stroke();
  return {scale, p};
}

/** Jersey colour of a team from match metadata, with a light-blue fallback. */
function teamColor(meta, teamId) {
  return meta?.teams?.find(t => Number(t.team_id) === Number(teamId))?.jersey_color || '#68bdeb';
}

/** Draw players with known XY in team colours (selected player larger, outlined) and the ball when present. */
function drawPlayers(c, p, frame, meta, selectedId) {
  const teamOf = new Map((meta?.players || []).map(pl => [Number(pl.player_id), pl.team_id]));
  for (const pl of frame?.players || []) {
    if (pl.x == null || pl.y == null) continue;
    const [x, y] = p(pl.x, pl.y);
    c.fillStyle = teamColor(meta, teamOf.get(Number(pl.player_id)));
    c.beginPath(); c.arc(x, y, Number(pl.player_id) === Number(selectedId) ? 4.5 : 3, 0, Math.PI * 2); c.fill();
    if (Number(pl.player_id) === Number(selectedId)) { c.strokeStyle = '#fff'; c.lineWidth = 1.5; c.stroke(); }
  }
  if (frame?.ball?.x != null) {
    const [bx, by] = p(frame.ball.x, frame.ball.y);
    c.fillStyle = '#fff'; c.beginPath(); c.arc(bx, by, 2, 0, Math.PI * 2); c.fill();
  }
}

/** Draw a line of `length` m from a pitch point along deg (optionally dashed); nothing when deg is null. */
function arrow(c, p, from, deg, length, color, dashed = false) {
  if (deg == null) return;
  const a = deg * Math.PI / 180, [x0, y0] = p(...from), [x1, y1] = p(
    from[0] + Math.cos(a) * length,
    from[1] + Math.sin(a) * length
  );
  c.save(); c.strokeStyle = color; c.lineWidth = 2; if (dashed) c.setLineDash([4, 3]);
  c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke(); c.restore();
}

/** Fill grid cells (values row-major over grid.x × grid.y) with colorFor(value); falsy colours are skipped. */
function drawGrid(c, p, scale, grid, values, colorFor) {
  const nx = grid.x.length, cellX = nx > 1
    ? grid.x[1] - grid.x[0]
    : 3, cellY = grid.y.length > 1 ? grid.y[1] - grid.y[0] : 3;
  values.forEach((v, i) => {
    const color = colorFor(v);
    if (!color) return;
    const gx = grid.x[i % nx], gy = grid.y[Math.floor(i / nx)];
    const [x, y] = p(gx - cellX / 2, gy + cellY / 2);  // the cell's top-left corner
    c.fillStyle = color; c.fillRect(x, y, cellX * scale + 0.5, cellY * scale + 0.5);
  });
}

/** Number fixed to d decimals with a suffix; '—' for null or NaN. */
const fmt = (v, d = 1, s = '') => (v == null || Number.isNaN(Number(v)) ? '—' : `${Number(v).toFixed(d)}${s}`);

/** Draw one analysis layer (reach, space, vision, options) on the pitch; returns detail lines describing it. */
export function renderAnalysis(canvas, layer, result, ctx) {
  const {c, w, h} = prep(canvas);
  if (!w || !h) return [];
  const {scale, p} = drawPitch(c, w, h, ctx.meta);
  const details = [];
  if (result?.status === 'available' && layer === 'space') {
    const attackTeam = ctx.meta?.teams?.find(t => t.side === result.attacking_side)?.team_id;
    const defendTeam = ctx.meta?.teams?.find(t => t.side !== result.attacking_side)?.team_id;
    drawGrid(c, p, scale, result.grid, result.grid.owner, v => v === 1 ? `${teamColor(ctx.meta, attackTeam)}55` : v === -1 ? `${teamColor(ctx.meta, defendTeam)}55` : 'rgba(200,200,200,0.12)');
    details.push(`Attack first ${fmt(result.attack_area_m2, 0, ' m²')} · defence first ${fmt(result.defense_area_m2, 0, ' m²')} · contested ${fmt(result.contested_area_m2, 0, ' m²')}`);
    details.push(`Valued (territorial proxy): attack ${fmt(result.attack_value, 0)} · defence ${fmt(result.defense_value, 0)}`);
  }
  if (result?.status === 'available' && layer === 'vision') {
    drawGrid(c, p, scale, result.grid, result.grid.p_visible, v => v > 0.02 ? `rgba(255,255,255,${(0.45 * v).toFixed(3)})` : null);
    const me = ctx.frame?.players?.find(pl => Number(pl.player_id) === Number(ctx.playerId));
    if (me) arrow(c, p, [me.x, me.y], result.head.head_deg, 12, '#ffd166');
    details.push(`Head direction ${fmt(result.head.head_deg, 0, '°')} ± ${fmt(result.head.spread_deg, 0, '°')} (${result.head.method.replace(/_/g, ' ')})`);
    const mates = result.targets.filter(t => t.teammate), seen = mates.filter(t => t.p_visible >= 0.5).length;
    details.push(`Teammates with estimated access ≥ 0.5: ${seen} of ${mates.length}`);
  }
  drawPlayers(c, p, ctx.frame, ctx.meta, ctx.playerId);
  if (result && layer === 'reach' && result.xy?.status === 'available') {
    const [cx, cy] = p(...result.xy.centre);
    c.strokeStyle = '#61cce6';
    c.lineWidth = 1.5;
    c.beginPath();
    c.arc(cx, cy, result.xy.radius_m * scale, 0, Math.PI * 2);
    c.stroke();
    if (result.pose?.status === 'available') {
      c.save(); c.strokeStyle = '#ffb347'; c.setLineDash([4, 3]); c.beginPath();
      result.pose.boundary.forEach(([x, y], i) => (i ? c.lineTo(...p(x, y)) : c.moveTo(...p(x, y))));
      c.closePath();
      c.stroke();
      c.restore();
    }
    if (result.facing?.facing_deg != null) arrow(c, p, result.xy.position, result.facing.facing_deg, 6, '#ffb347');
    details.push(`XY reach in ${result.horizon_ms} ms: radius ${fmt(result.xy.radius_m, 1, ' m')}${result.calibrated_horizon ? ' (calibrated horizon)' : ' (uncalibrated horizon)'}`);
    details.push(result.pose?.status === 'available' ? 'Pose-conditioned boundary (dashed): additive turn, uncalibrated' : `Pose-conditioned reach unavailable: ${(result.pose?.reason || 'unknown').replace(/_/g, ' ')}`);
  }
  if (result?.status === 'available' && layer === 'options') {
    const me = ctx.frame?.players?.find(pl => Number(pl.player_id) === Number(ctx.playerId));
    for (const o of result.options) {
      if (!me) break;
      c.save(); c.strokeStyle = o.feasible ? '#3ddc84' : '#ff6b6b'; c.lineWidth = 1.5; if (!o.feasible) c.setLineDash([3, 3]);
      c.globalAlpha = o.p_visible == null ? 0.6 : 0.35 + 0.65 * o.p_visible;
      c.beginPath(); c.moveTo(...p(me.x, me.y)); c.lineTo(...p(...o.target_xy)); c.stroke(); c.restore();
    }
    const a = result.awareness;
    details.push(`${a.n_feasible} feasible of ${a.n_options} options${result.in_possession ? '' : ' (team not in possession)'}`);
    details.push(a.status === 'available' ? `Opportunity exposure ${fmt(a.opportunity_exposure, 3)} · awareness gap ${fmt(a.awareness_gap, 3)}` : 'Visual access unavailable: exposure/gap not computed');
  }
  if (result && result.status === 'unavailable') details.push(`Unavailable: ${(result.reason || 'insufficient evidence').replace(/_/g, ' ')}`);
  return details;
}

/** Wire the on-demand analysis panel (layer buttons, analyse button, resize); returns {refresh, layers}. */
export function setupAnalysis({api, getContext}) {
  const canvas = document.getElementById('analysisCanvas');
  if (!canvas) return {refresh() {}};
  let layer = 'reach', last = null, token = 0;
  const note = document.getElementById('analysisNote'), list = document.getElementById('analysisDetails');
  /** Draw a result and list its details, model versions and moment, with its first limitation as the note. */
  const show = (result, ctx) => {
    const details = renderAnalysis(canvas, layer, result, ctx);
    const versions = result?.model_versions
      ? Object.entries(result.model_versions).map(([k, v]) => `${k}: ${v}`).join(', ')
      : result?.model_version || '';
    list.innerHTML = [...details, versions && `Models — ${versions}`, `Moment: period ${result?.period ?? '—'}, ${result?.timestamp_ms != null ? Math.floor(result.timestamp_ms / 60000) + ':' + String(Math.floor(result.timestamp_ms / 1000) % 60).padStart(2, '0') : '—'}`]
      .filter(Boolean).map(text => `<li>${escapeHtml(text)}</li>`).join('');
    note.textContent = result?.limitations?.[0] || 'EXPERIMENTAL estimates.';
    canvas.dataset.layer = layer;
    canvas.dataset.status = result?.status || (result?.xy ? result.xy.status : 'none');
  };
  /** Request the selected layer for the current moment; a token drops superseded responses, errors go to the note. */
  async function analyse() {
    const ctx = getContext();
    if (!ctx.matchId || ctx.timestampMs == null) return;
    const mine = ++token;
    note.textContent = 'Analysing this moment…';
    try {
      const result = layer === 'space' ? await api.space(ctx.matchId, ctx.timestampMs, ctx.period)
        : await api.analysis(layer === 'reach' ? 'reachability' : layer, ctx.matchId, ctx.playerId, ctx.timestampMs, ctx.period);
      if (mine !== token) return;
      last = {result, ctx};
      show(result, ctx);
    } catch (error) {
      if (mine !== token) return;
      list.innerHTML = '';
      note.textContent = `Analysis unavailable: ${error.message}`;
      canvas.dataset.layer = layer;
      canvas.dataset.status = 'error';
    }
  }
  document.querySelectorAll('[data-analysis-layer]').forEach(button => button.addEventListener('click', () => {
    layer = button.dataset.analysisLayer;
    document.querySelectorAll('[data-analysis-layer]').forEach(b => {
      b.classList.toggle('active', b === button); b.setAttribute('aria-pressed', String(b === button));
    });
    void analyse();
  }));
  document.getElementById('analyseMoment')?.addEventListener('click', () => void analyse());
  window.addEventListener('resize', () => { if (last) show(last.result, last.ctx); });
  return {refresh: () => void analyse(), layers: LAYERS};
}
