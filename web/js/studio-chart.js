/* Small SVG charts for Match Studio. Gaps in the data stay gaps (no line is drawn across
   a missing value), and every chart names its quantities and model versions. */

const NS = 'http://www.w3.org/2000/svg';
/** Creates an SVG element with the given attributes and optional text content. */
const el = (name, attrs = {}, text) => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text != null) node.textContent = text;
  return node;
};

/** Path segments over finite values; a null or a time gap > maxGap starts a new segment. */
export function segments(points, key, maxGap = 200) {
  const out = [];
  let current = [];
  let prevT = null;
  for (const p of points) {
    const v = p[key];
    if (v == null || !Number.isFinite(v) || (prevT != null && p.t - prevT > maxGap)) {
      if (current.length) out.push(current);
      current = [];
      if (v == null || !Number.isFinite(v)) { prevT = null; continue; }
    }
    current.push([p.t, v]);
    prevT = p.t;
  }
  if (current.length) out.push(current);
  return out;
}

/**
 * Time to the goal-side cover point: tracking-only (T_xy) vs with orientation (T_pose).
 * `onSeek(t)` is called on click/drag. Returns {update(t)} to move the cursor without redrawing.
 */
export function coverTimeChart(container, focal, {start, end, onSeek, markers = []} = {}) {
  container.replaceChildren();
  const W = 360, H = 150, pad = {l: 34, r: 10, t: 12, b: 22};
  const finite = focal.filter(f => Number.isFinite(f.t_xy_s));
  const maxV = Math.max(1, ...finite.map(f => Math.max(f.t_xy_s, f.t_pose_s ?? 0)));
  const yMax = Math.ceil(maxV * 2) / 2;
  /** Maps time t (ms) between start and end to SVG x inside the padding. */
  const x = t => pad.l + (t - start) / Math.max(1, end - start) * (W - pad.l - pad.r);
  /** Maps a time in seconds (0 to yMax) to SVG y, with 0 at the bottom. */
  const y = v => pad.t + (1 - v / yMax) * (H - pad.t - pad.b);
  const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img',
    'aria-label': 'Estimated time for the focal defender to reach the goal-side cover point over the episode: tracking only versus with measured body orientation'});
  svg.append(el('title', {}, 'Time to the goal-side cover point (s): tracking only (reach_xy_v1) vs with orientation (reach_pose_v1)'));
  for (let v = 0; v <= yMax + 1e-9; v += yMax <= 2 ? 0.5 : 1) {
    svg.append(el('line', {x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: 'rgba(233,239,243,.08)'}));
    svg.append(el('text', {x: pad.l - 6, y: y(v) + 3, 'text-anchor': 'end'}, `${v.toFixed(1)} s`));
  }
  // Shaded gap where both values exist: the orientation term (DRD).
  for (
    const seg of segments(focal.map(f => ({t: f.t, v: f.t_pose_s != null && f.t_xy_s != null ? f.t_pose_s : null})), 'v')
  ) {
    const xy = seg.map(([t]) => focal.find(f => f.t === t).t_xy_s);
    const d = seg.map(([t, v], i) => `${i ? 'L' : 'M'}${x(t)},${y(v)}`).join('') +
      seg.slice().reverse().map(([t], i) => `L${x(t)},${y(xy[seg.length - 1 - i])}`).join('') + 'Z';
    svg.append(el('path', {d, fill: 'rgba(195,155,255,.22)', stroke: 'none'}));
  }
  /** Appends one SVG path per gap-free segment of focal[key] in the given colour and optional dash pattern. */
  const line = (key, colour, dash) => {
    for (const seg of segments(focal, key)) {
      svg.append(el('path', {d: seg.map(([t, v], i) => `${i ? 'L' : 'M'}${x(t)},${y(v)}`).join(''),
        fill: 'none', stroke: colour, 'stroke-width': 2, 'stroke-dasharray': dash || '', 'stroke-linejoin': 'round'}));
    }
  };
  line('t_xy_s', 'var(--xy)');
  line('t_pose_s', 'var(--pose)', '5 3');
  for (const m of markers) {
    if (m.t < start || m.t > end) continue;
    svg.append(el('line', {x1: x(m.t), x2: x(m.t), y1: pad.t, y2: H - pad.b, stroke: m.colour || 'rgba(233,239,243,.35)', 'stroke-dasharray': '2 3'}));
    svg.append(el('text', {x: x(m.t) + 3, y: pad.t + 8, fill: m.colour || 'var(--text-3)'}, m.label));
  }
  const cursor = el('line', {x1: 0, x2: 0, y1: pad.t, y2: H - pad.b, stroke: 'var(--text)', 'stroke-width': 1.5});
  svg.append(cursor);
  svg.append(el('text', {x: pad.l, y: H - 6}, 'start'));
  svg.append(el('text', {x: W - pad.r, y: H - 6, 'text-anchor': 'end'}, 'end of episode'));
  /** Converts a pointer event's x position to an episode time (clamped to start..end) and passes it to onSeek. */
  const seekFrom = event => {
    const r = svg.getBoundingClientRect();
    const px = (event.clientX - r.left) / r.width * W;
    onSeek?.(start + Math.max(0, Math.min(1, (px - pad.l) / (W - pad.l - pad.r))) * (end - start));
  };
  let dragging = false;
  svg.addEventListener('pointerdown', e => { dragging = true; svg.setPointerCapture(e.pointerId); seekFrom(e); });
  svg.addEventListener('pointermove', e => { if (dragging) seekFrom(e); });
  svg.addEventListener('pointerup', () => { dragging = false; });
  container.append(svg);
  /** Moves the cursor line to time t (clamped to the episode) without redrawing the chart. */
  const update = t => {
    const px = x(Math.max(start, Math.min(end, t)));
    cursor.setAttribute('x1', px);
    cursor.setAttribute('x2', px);
  };
  return {update};
}

/** Step chart of model-feasible passing options for the player on the ball. */
export function optionsChart(container, options, {start, end, holderId, onSeek} = {}) {
  container.replaceChildren();
  const W = 360, H = 96, pad = {l: 34, r: 10, t: 10, b: 20};
  const pts = options.filter(o => o.status === 'available').map(o => ({t: o.t, n: o.options.filter(x => x.feasible).length,
    total: o.options.length, mine: o.holder_id === holderId}));
  const maxN = Math.max(1, ...pts.map(p => p.total));
  /** Maps time t (ms) between start and end to SVG x inside the padding. */
  const x = t => pad.l + (t - start) / Math.max(1, end - start) * (W - pad.l - pad.r);
  /** Maps an option count (0 to maxN) to SVG y, with 0 at the bottom. */
  const y = v => pad.t + (1 - v / maxN) * (H - pad.t - pad.b);
  const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Number of model-feasible passing options for the player on the ball, every 0.5 seconds'});
  svg.append(el('title', {}, 'Model-feasible passing options (opportunities_v1), every 0.5 s'));
  for (const v of [0, maxN]) {
    svg.append(el('line', {x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: 'rgba(233,239,243,.08)'}));
    svg.append(el('text', {x: pad.l - 6, y: y(v) + 3, 'text-anchor': 'end'}, String(v)));
  }
  const bw = Math.max(3, (W - pad.l - pad.r) / Math.max(1, (end - start) / 500) - 2);
  for (const p of pts) {
    svg.append(el('rect', {x: x(p.t) - bw / 2, y: y(p.n), width: bw, height: y(0) - y(p.n), rx: 1.5,
      fill: p.mine ? 'var(--feasible)' : 'rgba(55,211,154,.35)'}));
  }
  const cursor = el('line', {x1: 0, x2: 0, y1: pad.t, y2: H - pad.b, stroke: 'var(--text)', 'stroke-width': 1.5});
  svg.append(cursor);
  svg.addEventListener('click', e => {
    const r = svg.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width * W;
    onSeek?.(start + Math.max(0, Math.min(1, (px - pad.l) / (W - pad.l - pad.r))) * (end - start));
  });
  container.append(svg);
  return {update: t => {
    const px = x(Math.max(start, Math.min(end, t))); cursor.setAttribute('x1', px); cursor.setAttribute('x2', px);
  }};
}

/** Coverage bars with 95% CI against a target line (Insights). */
export function coverageChart(series, target = 0.95) {
  const W = 320, H = 110, pad = {l: 64, r: 16, t: 10, b: 22};
  const lo = 0.85, hi = 1.0;
  /** Maps a coverage proportion on the 0.85-1.0 axis to SVG x (not clamped). */
  const x = v => pad.l + (v - lo) / (hi - lo) * (W - pad.l - pad.r);
  const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, class: 'chart-svg', role: 'img',
    'aria-label': `Held-out coverage of the 1 second reachable region by match, with 95% intervals; target ${Math.round(target * 100)}%`});
  const rowH = (H - pad.t - pad.b) / Math.max(1, series.length);
  series.forEach((s, i) => {
    const cy = pad.t + rowH * (i + .5);
    svg.append(el('text', {x: pad.l - 8, y: cy + 4, 'text-anchor': 'end'}, s.label));
    svg.append(el('line', {x1: x(s.ci[0]), x2: x(s.ci[1]), y1: cy, y2: cy, stroke: 'var(--xy)', 'stroke-width': 8, 'stroke-linecap': 'round', opacity: .35}));
    svg.append(el('circle', {cx: x(s.value), cy, r: 5, fill: 'var(--xy)'}));
    svg.append(el('text', {x: x(s.value), y: cy - 9, 'text-anchor': 'middle', fill: 'var(--text)'}, `${(s.value * 100).toFixed(1)}%`));
  });
  svg.append(el('line', {x1: x(target), x2: x(target), y1: pad.t - 4, y2: H - pad.b + 2, stroke: 'var(--text-3)', 'stroke-dasharray': '3 3'}));
  svg.append(el('text', {x: x(target), y: H - 6, 'text-anchor': 'middle'}, `${Math.round(target * 100)}% target`));
  svg.append(el('text', {x: x(lo), y: H - 6, 'text-anchor': 'start'}, '85%'));
  svg.append(el('text', {x: x(hi), y: H - 6, 'text-anchor': 'end'}, '100%'));
  return svg;
}

/** Model vs baseline accuracy bars (Insights). */
export function accuracyChart(series) {
  const W = 340, H = 120, pad = {l: 64, r: 92, t: 8, b: 22};
  /** Maps a top-1 accuracy on the 0-0.4 axis to SVG x (not clamped). */
  const x = v => pad.l + v / 0.4 * (W - pad.l - pad.r);
  const svg = el('svg', {viewBox: `0 0 ${W} ${H}`, class: 'chart-svg', role: 'img',
    'aria-label': 'Top-1 accuracy of the XY pass-target model versus the nearest-teammate baseline by held-out match'});
  const rowH = (H - pad.t - pad.b) / Math.max(1, series.length);
  series.forEach((s, i) => {
    const y0 = pad.t + rowH * i + 6;
    svg.append(el('text', {x: pad.l - 8, y: y0 + 14, 'text-anchor': 'end'}, s.label));
    svg.append(el('rect', {x: pad.l, y: y0, width: x(s.model) - pad.l, height: 10, rx: 2, fill: 'var(--feasible)'}));
    svg.append(el('text', {x: x(s.model) + 4, y: y0 + 9}, `model ${s.model.toFixed(3)}`));
    svg.append(el('rect', {x: pad.l, y: y0 + 13, width: x(s.baseline) - pad.l, height: 10, rx: 2, fill: 'var(--text-3)'}));
    svg.append(el('text', {x: x(s.baseline) + 4, y: y0 + 22}, `nearest ${s.baseline.toFixed(3)}`));
  });
  svg.append(el('text', {x: pad.l, y: H - 6}, '0'));
  svg.append(el('text', {x: x(0.4), y: H - 6, 'text-anchor': 'end'}, '0.40 top-1'));
  return svg;
}
