/* Match Studio 2D renderer (motion_v1, docs/spec/32 section 5).

   Draws one precomputed episode bundle: SOURCE tracking at 10 Hz, measured facing joined
   within ±20 ms, and labelled model layers. Display rules:
   - positions blend only between consecutive frames <= 200 ms apart, never across gaps;
   - model layers use the frame at or before the displayed time, blended with the next
     frame only when both frames carry that layer;
   - facing is drawn only where measured and resolved; otherwise a "no measured pose" tag;
   - extrapolated (not detected) players have a dashed outline;
   - pitch y points up, as in SkillCorner's own Tracking Viewer. */

const MAX_BLEND_MS = 200;
const TRAIL_MS = 2000;
const ANNOTATION_MS = 1600;
const RAYS = 36;

/** Trimmed value of a CSS custom property on the document root ('' when unset). */
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
/** Linear interpolation from a to b at fraction t (not clamped). */
const lerp = (a, b, t) => a + (b - a) * t;
/** Clamps v to the closed range [lo, hi]. */
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
/** Cubic ease-out of t, with t clamped to [0, 1]. */
const easeOut = t => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
/** Interpolates angles in degrees along the shorter arc; the result is not wrapped to [0, 360). */
const angleLerp = (a, b, t) => a + ((((b - a) % 360) + 540) % 360 - 180) * t;

let hatch = null;
/** Repeating diagonal-hatch fill for context c; the 8 px tile is built once with the first colour and cached. */
function hatchPattern(c, colour) {
  if (!hatch) {
    const tile = document.createElement('canvas');
    tile.width = tile.height = 8;
    const t = tile.getContext('2d');
    t.strokeStyle = colour; t.lineWidth = 1.5;
    t.beginPath();
    t.moveTo(0, 8);
    t.lineTo(8, 0);
    t.moveTo(-2, 2);
    t.lineTo(2, -2);
    t.moveTo(6, 10);
    t.lineTo(10, 6);
    t.stroke();
    hatch = tile;
  }
  return c.createPattern(hatch, 'repeat');
}

/** CSS rgba() string for a 3- or 6-digit hex colour at the given alpha; invalid input falls back to #9fb3c0. */
export function colourFor(hex, alpha = 1) {
  const raw = /^#?([0-9a-f]{6}|[0-9a-f]{3})$/i.exec(hex || '') ? hex.replace('#', '') : '9fb3c0';
  const full = raw.length === 3 ? raw.split('').map(c => c + c).join('') : raw;
  const n = parseInt(full, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}

/** Index of the last element with t <= time (binary search); -1 when before the first. */
export function floorIndex(items, time) {
  let lo = 0, hi = items.length - 1, found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (items[mid].t <= time) { found = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return found;
}

/** Display-only XY at `time`: blend only within one <=200 ms step, else hold the frame at/before time. */
export function positionsAt(frames, time) {
  const i = floorIndex(frames, time);
  if (i < 0) return new Map();
  const a = frames[i], b = frames[i + 1];
  const out = new Map(a.players.map(p => [p[0], {x: p[1], y: p[2], detected: p[3]}]));
  if (!b || b.t - a.t > MAX_BLEND_MS || time <= a.t) return out;
  const k = (time - a.t) / (b.t - a.t);
  for (const p of b.players) {
    const prev = out.get(p[0]);
    if (prev) out.set(p[0], {x: lerp(prev.x, p[1], k), y: lerp(prev.y, p[2], k), detected: prev.detected && p[3]});
  }
  return out;
}

/** Display-only ball XYZ at `time`: blended within one <=200 ms step, else held; null when no ball at/before time. */
export function ballAt(frames, time) {
  const i = floorIndex(frames, time);
  if (i < 0) return null;
  const a = frames[i].ball, nb = frames[i + 1];
  if (!a) return null;
  if (!nb?.ball || nb.t - frames[i].t > MAX_BLEND_MS) return a;
  const k = (time - frames[i].t) / (nb.t - frames[i].t);
  return {
    x: lerp(a.x, nb.ball.x, k),
    y: lerp(a.y, nb.ball.y, k),
    z: lerp(a.z ?? 0, nb.ball.z ?? 0, k),
    detected: a.detected
  };
}

/** Focal model state at `time`: frame at/before time, blended with the next only where both have the layer. */
export function focalAt(focal, time) {
  const i = floorIndex(focal, time);
  if (i < 0) return null;
  const a = focal[i], b = focal[i + 1];
  if (!b || b.t - a.t > MAX_BLEND_MS || time <= a.t) return {...a, blend: 0};
  const k = (time - a.t) / (b.t - a.t);
  const out = {...a, blend: k};
  if (a.reach_xy && b.reach_xy) {
    out.reach_xy = a.reach_xy.map((d, j) => ({
      ...d,
      centre: [lerp(d.centre[0], b.reach_xy[j].centre[0], k), lerp(d.centre[1], b.reach_xy[j].centre[1], k)],
      radius_m: lerp(d.radius_m, b.reach_xy[j].radius_m, k)
    }));
  }
  if (a.reach_pose && b.reach_pose) {
    out.reach_pose = {
      ...a.reach_pose,
      boundary: a.reach_pose.boundary.map(
        (p, j) => [lerp(p[0], b.reach_pose.boundary[j][0], k), lerp(p[1], b.reach_pose.boundary[j][1], k)]
      )
    };
  }
  if (a.facing?.torso_deg != null && b.facing?.torso_deg != null) {
    out.facing = {
      ...a.facing,
      torso_deg: angleLerp(a.facing.torso_deg, b.facing.torso_deg, k),
      head_deg: a.facing.head_deg != null && b.facing.head_deg != null
        ? angleLerp(a.facing.head_deg, b.facing.head_deg, k)
        : null
    };
  }
  if (a.cover_point && b.cover_point) out.cover_point = [
    lerp(a.cover_point[0], b.cover_point[0], k),
    lerp(a.cover_point[1], b.cover_point[1], k)
  ];
  return out;
}

/** Event callouts (SOURCE Dynamic Events) shown around their timestamps. */
export function buildAnnotations(bundle) {
  /** Short name of a player id from the bundle, or 'player' when unknown. */
  const name = id => bundle.players?.[String(id)]?.short_name || 'player';
  const verbs = {pressing: 'presses', pressure: 'pressure', recovery_press: 'recovery press', counter_press: 'counter-press'};
  const out = [];
  for (const e of bundle.events || []) {
    if (e.event_type === 'on_ball_engagement') out.push({t: e.t, player: e.player_id, kind: 'engage', text: `${name(e.player_id)}: ${verbs[e.subtype] || 'engages'}`});
    if (e.event_type === 'off_ball_run') out.push({t: e.t, player: e.player_id, kind: 'run', text: `${name(e.player_id)}: run${e.subtype ? ` (${e.subtype.replace(/_/g, ' ')})` : ''}`});
    if (e.event_type === 'player_possession' && e.end_t != null) {
      if (e.end_type === 'pass') out.push({t: e.end_t, player: e.player_id, kind: 'pass', text: `Pass → ${e.target_name || 'teammate'}${e.pass_outcome ? ` (${e.pass_outcome})` : ''}`});
      else if (e.end_type === 'shot') out.push({t: e.end_t, player: e.player_id, kind: 'shot', text: `Shot · ${name(e.player_id)}`});
      else if (e.end_type) out.push({t: e.end_t, player: e.player_id, kind: 'end', text: `${name(e.player_id)}: ${e.end_type.replace(/_/g, ' ')}`});
    }
  }
  return out.sort((a, b) => a.t - b.t);
}

/** View box in metres: the padded pitch for 'full' (or no bundle), else a box around the focal pair and nearby ball. */
export function episodeBounds(bundle, mode = 'auto') {
  const L = bundle?.pitch?.length_m || 105, W = bundle?.pitch?.width_m || 68;
  if (mode === 'full' || !bundle) return {x0: -L / 2 - 4, x1: L / 2 + 4, y0: -W / 2 - 4, y1: W / 2 + 4};
  const pts = [];
  for (const f of bundle.focal) if (f.x != null) pts.push([f.x, f.y]);
  for (const c of bundle.carrier_track || []) if (c.x != null) pts.push([c.x, c.y]);
  // The ball counts only while it is near the focal pair (a long pass or clearance should not zoom out the story).
  const near = new Map((bundle.carrier_track || []).map(c => [c.t, c]));
  for (const fr of bundle.frames) {
    const c = near.get(fr.t);
    if (fr.ball && c?.x != null && Math.hypot(fr.ball.x - c.x, fr.ball.y - c.y) < 20) pts.push([fr.ball.x, fr.ball.y]);
  }
  if (!pts.length) return episodeBounds(bundle, 'full');
  let x0 = Math.min(...pts.map(p => p[0])) - 12, x1 = Math.max(...pts.map(p => p[0])) + 12;
  let y0 = Math.min(...pts.map(p => p[1])) - 10, y1 = Math.max(...pts.map(p => p[1])) + 10;
  const minW = 44, minH = 30;
  if (x1 - x0 < minW) { const c = (x0 + x1) / 2; x0 = c - minW / 2; x1 = c + minW / 2; }
  if (y1 - y0 < minH) { const c = (y0 + y1) / 2; y0 = c - minH / 2; y1 = c + minH / 2; }
  return {
    x0: Math.max(x0, -L / 2 - 6),
    x1: Math.min(x1, L / 2 + 6),
    y0: Math.max(y0, -W / 2 - 6),
    y1: Math.min(y1, W / 2 + 6)
  };
}

/** Tight view for Compare: defender, carrier, cover point and reach regions at the focus time. */
export function compareBounds(bundle, t) {
  const f = focalAt(bundle.focal, t);
  if (!f || f.x == null) return episodeBounds(bundle, 'auto');
  const pts = [[f.x, f.y]];
  const ci = floorIndex(bundle.carrier_track || [], t);
  const c = ci >= 0 ? bundle.carrier_track[ci] : null;
  if (c?.x != null) pts.push([c.x, c.y]);
  if (f.cover_point) pts.push(f.cover_point);
  for (const d of f.reach_xy || []) pts.push(
    [d.centre[0] - d.radius_m, d.centre[1] - d.radius_m],
    [d.centre[0] + d.radius_m, d.centre[1] + d.radius_m]
  );
  for (const q of f.reach_pose?.boundary || []) pts.push(q);
  let x0 = Math.min(...pts.map(p => p[0])) - 7, x1 = Math.max(...pts.map(p => p[0])) + 7;
  let y0 = Math.min(...pts.map(p => p[1])) - 6, y1 = Math.max(...pts.map(p => p[1])) + 6;
  const minW = 30, minH = 20;
  if (x1 - x0 < minW) { const m = (x0 + x1) / 2; x0 = m - minW / 2; x1 = m + minW / 2; }
  if (y1 - y0 < minH) { const m = (y0 + y1) / 2; y0 = m - minH / 2; y1 = m + minH / 2; }
  return {x0, x1, y0, y1};
}

/** Canvas renderer for one Match Studio episode: pitch, players, ball, trails and step-dependent model layers. */
export class StudioPitch {
  /** Binds the 2D canvas, sets the default scene and full-pitch view, and redraws whenever the canvas resizes. */
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.bundle = null;
    this.time = 0;
    this.scene = {step: 'observe', mode: 'both', framing: 'auto'};
    this.view = episodeBounds(null, 'full');
    this.tweens = new Map();
    this.reducedMotion = false;
    this.annotations = [];
    this.focalTrack = [];
    this.resizeObserver = new ResizeObserver(() => this.draw());
    this.resizeObserver.observe(canvas);
  }

  /** Clear every overlay synchronously (no stale model state from a previous episode). */
  setEpisode(bundle) {
    this.bundle = bundle;
    this.tweens.clear();
    this.annotations = bundle ? buildAnnotations(bundle) : [];
    this.focalTrack = bundle ? bundle.focal : [];
    this.carrierTrack = bundle ? bundle.carrier_track || [] : [];
    this.target = bundle ? this.framingTarget() : episodeBounds(null, 'full');
    this.view = {...this.target};
    this.draw();
  }

  /** When true, later tweens are skipped and the camera jumps straight to its target. */
  setReducedMotion(value) { this.reducedMotion = Boolean(value); }

  /** Sets the displayed time (ms, the bundle's `t` clock) without redrawing. */
  setTime(t) { this.time = t; }

  /** Merges a scene patch (step, mode, framing, focusT) and starts the ring, morph, lane or camera tweens it needs. */
  setScene(patch) {
    const before = this.scene;
    this.scene = {...this.scene, ...patch};
    const now = performance.now();
    if (patch.step && patch.step !== before.step) {
      if (['compare'].includes(patch.step)) {
        this.tween('rings', 0, 1, 650, now);
        this.tween('morph', 0, 1, 850, now + 700);
      }
      if (patch.step === 'understand') this.tween('lanes', 0, 1, 900, now);
    }
    if (patch.mode && patch.mode !== before.mode && patch.mode !== 'xy') this.tween('morph', 0, 1, 850, now);
    if (this.bundle && (patch.framing !== undefined || patch.step !== undefined || patch.focusT !== undefined)) {
      const target = this.framingTarget();
      const v = this.target || this.view;
      if (
        Math.abs(target.x0 - v.x0) + Math.abs(target.x1 - v.x1)
          + Math.abs(target.y0 - v.y0) + Math.abs(target.y1 - v.y1) > .5
      ) {
        const from = {...this.view};
        this.target = target;
        this.tween('camera', 0, 1, 700, now, from);
      }
    }
  }

  /** Camera target bounds for the scene: full pitch, the tight Compare view at focusT, or the auto episode framing. */
  framingTarget() {
    if (this.scene.framing === 'full') return episodeBounds(this.bundle, 'full');
    if (this.scene.step === 'compare' && this.scene.focusT != null) return compareBounds(this.bundle, this.scene.focusT);
    return episodeBounds(this.bundle, 'auto');
  }

  /** Restarts the reach-ring grow and the XY-to-pose morph animations (the morph starts 700 ms later). */
  replayMorph() { this.tween('rings', 0, 1, 650, performance.now()); this.tween('morph', 0, 1, 850, performance.now() + 700); }

  /** Registers a named tween (start in performance.now() ms); reduced motion drops it and snaps the camera. */
  tween(name, from, to, duration, start, payload) {
    if (this.reducedMotion || duration <= 0) {
      this.tweens.delete(name);
      if (name === 'camera') this.view = {...this.target};
      return;
    }
    this.tweens.set(name, {from, to, duration, start, payload});
  }

  /** Eased current value of a named tween at `now`; deletes it once finished, and returns `fallback` when absent. */
  value(name, now, fallback = 1) {
    const tw = this.tweens.get(name);
    if (!tw) return fallback;
    const k = easeOut((now - tw.start) / tw.duration);
    if (now >= tw.start + tw.duration) { this.tweens.delete(name); return tw.to; }
    return lerp(tw.from, tw.to, now < tw.start ? 0 : k);
  }

  /** True while any tween has not finished at `now`, including tweens scheduled to start later. */
  animating(now = performance.now()) {
    for (const tw of this.tweens.values()) if (now < tw.start + tw.duration) return true;
    return false;
  }

  /** World (m) -> screen (CSS px), y up. */
  layout() {
    const r = this.canvas.getBoundingClientRect();
    const w = Math.max(1, r.width), h = Math.max(1, r.height);
    const v = this.view, pad = 12;
    const scale = Math.max(0.05, Math.min((w - 2 * pad) / (v.x1 - v.x0), (h - 2 * pad) / (v.y1 - v.y0)));
    const cx = (v.x0 + v.x1) / 2, cy = (v.y0 + v.y1) / 2;
    return {w, h, scale, p: (x, y) => [w / 2 + (x - cx) * scale, h / 2 - (y - cy) * scale]};
  }

  /** Renders the current time and scene, and mirrors episode, time, step and pose-layer state as data attributes. */
  draw(now = performance.now()) {
    const dpr = window.devicePixelRatio || 1;
    const r = this.canvas.getBoundingClientRect();
    if (r.width < 40 || r.height < 40) return;   // hidden or collapsed: nothing to draw
    const W = Math.max(1, Math.round(r.width * dpr)), H = Math.max(1, Math.round(r.height * dpr));
    if (this.canvas.width !== W || this.canvas.height !== H) { this.canvas.width = W; this.canvas.height = H; }
    const c = this.ctx;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const cam = this.tweens.get('camera');
    if (cam) {
      const k = this.value('camera', now, 1);
      this.view = {x0: lerp(cam.payload.x0, this.target.x0, k), x1: lerp(cam.payload.x1, this.target.x1, k),
        y0: lerp(cam.payload.y0, this.target.y0, k), y1: lerp(cam.payload.y1, this.target.y1, k)};
    }
    const L = this.layout();
    this.drawPitch(c, L);
    const b = this.bundle;
    this.canvas.dataset.episode = b ? b.episode_id : '';
    if (!b) return;
    this.wedge = this.turnLabel = this.coverLabel = null;
    const t = this.time, step = this.scene.step, mode = this.scene.mode;
    const pos = positionsAt(b.frames, t);
    const focal = focalAt(this.focalTrack, t);
    const defenderId = b.actors.defender?.player_id, carrierId = b.actors.carrier?.player_id;
    const me = pos.get(defenderId);
    const showReach = ['compare', 'explain', 'evidence'].includes(step) || this.scene.pinnedReach;
    const showCover = step !== 'observe';
    const showFacing = step !== 'observe' && step !== 'understand';
    this.drawDefendedGoal(c, L);
    if (showReach && focal) this.drawReach(c, L, focal, mode, now);
    if (step === 'understand') this.drawLanes(c, L, pos, now);
    if (showCover && focal?.cover_point && me) this.drawCover(c, L, me, focal.cover_point, step === 'understand' || step === 'compare');
    this.drawTrails(c, L, t, defenderId, carrierId);
    this.drawPlayers(c, L, pos, defenderId, carrierId);
    const ball = ballAt(b.frames, t);
    if (ball) this.drawBall(c, L, ball);
    if (showFacing && me) this.drawFacing(c, L, me, focal);
    this.drawLabels(c, L, pos, defenderId, carrierId, showFacing ? focal : null);
    this.drawAnnotations(c, L, pos, t);
    this.drawScale(c, L);
    this.canvas.dataset.time = String(Math.round(t));
    this.canvas.dataset.step = step;
    this.canvas.dataset.poseLayer = focal?.reach_pose && mode !== 'xy' && showReach
      ? 'drawn'
      : focal?.facing?.torso_deg == null ? 'missing' : 'hidden';
  }

  /** Paints the background, striped turf and pitch markings, using the bundle's pitch size or 105 x 68 m. */
  drawPitch(c, {w, h, scale, p}) {
    const L = this.bundle?.pitch?.length_m || 105, W = this.bundle?.pitch?.width_m || 68;
    c.fillStyle = css('--bg') || '#0a0f13';
    c.fillRect(0, 0, w, h);
    const [ax, ay] = p(-L / 2, W / 2), [bx, by] = p(L / 2, -W / 2);
    c.fillStyle = css('--turf-1') || '#0f2a20';
    c.fillRect(ax - 3 * scale, ay - 3 * scale, bx - ax + 6 * scale, by - ay + 6 * scale);
    const stripes = 12;
    for (let i = 0; i < stripes; i++) {
      if (i % 2) continue;
      const [sx] = p(-L / 2 + i * L / stripes, 0), [ex] = p(-L / 2 + (i + 1) * L / stripes, 0);
      c.fillStyle = 'rgba(255,255,255,0.025)';
      c.fillRect(sx, ay, ex - sx, by - ay);
    }
    c.strokeStyle = css('--pitch-line') || 'rgba(226,240,233,.55)';
    c.lineWidth = 1.2;
    /** Strokes the rectangle with corners (x0, y0) and (x1, y1) in pitch metres. */
    const rect = (x0, y0, x1, y1) => {
      const [a1, a2] = p(x0, y1), [b1, b2] = p(x1, y0);
      c.strokeRect(a1, a2, b1 - a1, b2 - a2);
    };
    rect(-L / 2, -W / 2, L / 2, W / 2);
    c.beginPath(); c.moveTo(...p(0, -W / 2)); c.lineTo(...p(0, W / 2)); c.stroke();
    c.beginPath(); c.arc(...p(0, 0), 9.15 * scale, 0, Math.PI * 2); c.stroke();
    for (const s of [-1, 1]) {
      const gx = s * L / 2;
      rect(Math.min(gx, gx - s * 16.5), -20.16, Math.max(gx, gx - s * 16.5), 20.16);
      rect(Math.min(gx, gx - s * 5.5), -9.16, Math.max(gx, gx - s * 5.5), 9.16);
      rect(Math.min(gx, gx + s * 2), -3.66, Math.max(gx, gx + s * 2), 3.66);
      const [px, py] = p(gx - s * 11, 0);
      c.fillStyle = c.strokeStyle; c.beginPath(); c.arc(px, py, 1.6, 0, Math.PI * 2); c.fill();
      const d = Math.acos(5.5 / 9.15);
      c.beginPath();
      const [cxp, cyp] = p(gx - s * 11, 0);
      if (s < 0) c.arc(cxp, cyp, 9.15 * scale, -d, d); else c.arc(cxp, cyp, 9.15 * scale, Math.PI - d, Math.PI + d);
      c.stroke();
    }
  }

  /** Writes "<team> goal" beside the defending team's goal; skipped when the goal or team is unknown. */
  drawDefendedGoal(c, {p, scale}) {
    const goal = this.bundle.actors.defended_goal_xy;
    const team = this.bundle.actors.defender?.team_short;
    if (!goal || !team) return;
    const [gx, gy] = p(goal[0], goal[1]);
    c.save();
    c.fillStyle = 'rgba(233,239,243,.6)';
    c.font = `600 11px ${css('--font') || 'system-ui'}`;
    c.textAlign = goal[0] < 0 ? 'left' : 'right';
    c.fillText(`${team} goal`, gx + (goal[0] < 0 ? 6 : -6), gy - 4.2 * scale);
    c.restore();
  }

  /** Draws XY reach disks and the pose reach boundary (morphed from its disk) per mode; 'both' hatches XY-only area. */
  drawReach(c, {p, scale}, focal, mode, now) {
    const ring = this.value('rings', now, 1);
    const morph = this.value('morph', now, 1);
    const xyColour = css('--xy'), poseColour = css('--pose');
    if (focal.reach_xy && mode !== 'pose') {
      const discs = [...focal.reach_xy].reverse();
      for (const d of discs) {
        const [x, y] = p(d.centre[0], d.centre[1]);
        const r = Math.max(0, d.radius_m * scale * ring);
        const main = d.horizon_s === 1;
        c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2);
        c.fillStyle = colourFor(xyColour, main ? .14 : .06); c.fill();
        c.lineWidth = main ? 2 : 1;
        c.setLineDash(main ? [] : [3, 4]);
        c.strokeStyle = colourFor(xyColour, main ? .95 : .5); c.stroke();
        c.setLineDash([]);
        if (main && scale > 6 && ring > .95) {
          c.fillStyle = colourFor(xyColour, .9); c.font = `600 10px ${css('--font')}`; c.textAlign = 'center';
          c.fillText('1 s', x, y - r - 4);
        }
      }
    }
    if (mode !== 'xy' && focal.reach_pose && focal.reach_xy) {
      const disc = focal.reach_xy.find(d => d.horizon_s === focal.reach_pose.horizon_s) || focal.reach_xy[1];
      const pts = focal.reach_pose.boundary.map(([bx, by], j) => {
        const a = (2 * Math.PI * j) / RAYS;
        const cx = disc.centre[0] + disc.radius_m * Math.cos(a), cy = disc.centre[1] + disc.radius_m * Math.sin(a);
        return p(lerp(cx, bx, morph), lerp(cy, by, morph));
      });
      if (mode === 'both' && morph > .05) {
        // Area the tracking-only model reaches in 1 s but the orientation-aware model does not.
        const [dx, dy] = p(disc.centre[0], disc.centre[1]);
        c.save();
        c.beginPath(); c.arc(dx, dy, Math.max(0, disc.radius_m * scale * ring), 0, Math.PI * 2);
        pts.slice().reverse().forEach(([x, y], j) => (j ? c.lineTo(x, y) : c.moveTo(x, y)));
        c.closePath();
        c.globalAlpha = .55 * morph;
        c.fillStyle = hatchPattern(c, colourFor(poseColour, .9));
        c.fill('evenodd');
        c.restore();
      }
      c.beginPath();
      pts.forEach(([x, y], j) => (j ? c.lineTo(x, y) : c.moveTo(x, y)));
      c.closePath();
      c.fillStyle = colourFor(poseColour, .16 * morph); c.fill();
      c.setLineDash([6, 4]);
      c.lineWidth = 2.2;
      c.strokeStyle = colourFor(poseColour, .45 + .55 * morph);
      c.stroke();
      c.setLineDash([]);
    }
  }

  /** Passing-options entry at or before time t, or null before the first one. */
  lanesAt(t) {
    const opts = this.bundle.options || [];
    const i = floorIndex(opts, t);
    return i < 0 ? null : opts[i];
  }

  /** Draws lanes from the ball holder to each receiver (solid if feasible, dashed if not), grown by the lanes tween. */
  drawLanes(c, {p}, pos, now) {
    const entry = this.lanesAt(this.time);
    if (!entry || entry.status !== 'available') return;
    const holder = pos.get(entry.holder_id);
    if (!holder) return;
    const k = this.value('lanes', now, 1);
    for (const o of entry.options) {
      const mate = pos.get(o.receiver_id);
      if (!mate) continue;
      const [x0, y0] = p(holder.x, holder.y), [x1, y1] = p(mate.x, mate.y);
      c.save();
      c.strokeStyle = o.feasible ? css('--feasible') : colourFor(css('--infeasible'), .7);
      c.lineWidth = o.feasible ? 2.2 : 1.4;
      if (!o.feasible) c.setLineDash([4, 5]);
      c.globalAlpha = o.feasible ? .9 : .65;
      c.beginPath(); c.moveTo(x0, y0); c.lineTo(lerp(x0, x1, k), lerp(y0, y1, k)); c.stroke();
      c.restore();
    }
  }

  /** Draws a dashed link from the defender to the cover-point diamond; records the label anchor when emphasised. */
  drawCover(c, {p}, me, cover, emphasis) {
    this.coverLabel = null;
    const [x, y] = p(cover[0], cover[1]), [mx, my] = p(me.x, me.y);
    c.save();
    c.setLineDash([2, 4]); c.strokeStyle = 'rgba(233,239,243,.55)'; c.lineWidth = 1.2;
    c.beginPath(); c.moveTo(mx, my); c.lineTo(x, y); c.stroke(); c.setLineDash([]);
    c.translate(x, y); c.rotate(Math.PI / 4);
    c.strokeStyle = css('--observed'); c.lineWidth = 2; c.fillStyle = 'rgba(10,15,19,.8)';
    c.fillRect(-5, -5, 10, 10); c.strokeRect(-5, -5, 10, 10);
    c.restore();
    this.coverLabel = emphasis ? [x, y] : null;
  }

  /** Draws fading 2 s trails for the carrier, defender and ball, broken at gaps over 200 ms. */
  drawTrails(c, {p}, t, defenderId, carrierId) {
    const frames = this.bundle.frames;
    const end = floorIndex(frames, t);
    if (end < 0) return;
    /** Strokes one fading trail backwards from the current frame, reading XY with getter and breaking at gaps. */
    const draw = (getter, colour, width) => {
      let prev = null, started = false;
      c.lineWidth = width; c.lineCap = 'round';
      for (let i = end; i >= 0 && frames[i].t >= t - TRAIL_MS; i--) {
        const pt = getter(frames[i]);
        if (!pt || (prev && prev.t - frames[i].t > MAX_BLEND_MS)) { prev = null; started = false; continue; }
        const [x, y] = p(pt.x, pt.y);
        if (prev) {
          c.strokeStyle = colourFor(colour, .75 * (1 - (t - frames[i].t) / TRAIL_MS));
          c.beginPath(); c.moveTo(prev.sx, prev.sy); c.lineTo(x, y); c.stroke();
        }
        prev = {t: frames[i].t, sx: x, sy: y}; started = true;
      }
      return started;
    };
    /** Returns a per-frame getter of the given player's XY, or null when the player is absent from that frame. */
    const player = id => fr => { const q = fr.players.find(r => r[0] === id); return q ? {x: q[1], y: q[2]} : null; };
    draw(player(carrierId), '#e9eff3', 2.5);
    draw(player(defenderId), css('--pose') || '#c39bff', 3);
    draw(fr => fr.ball, '#ffffff', 1.5);
  }

  /** Draws team-coloured player discs (focal pair ringed, extrapolated dashed, numbers when zoomed); stores pos. */
  drawPlayers(c, {p, scale}, pos, defenderId, carrierId) {
    const teams = new Map((this.bundle.actors.teams || []).map(t => [t.team_id, t]));
    const r0 = clamp(0.85 * scale, 5, 11);
    for (const [id, q] of pos) {
      const info = this.bundle.players?.[String(id)] || {};
      const team = teams.get(info.team_id);
      const focal = id === defenderId || id === carrierId;
      const [x, y] = p(q.x, q.y);
      const r = focal ? r0 * 1.25 : r0;
      c.save();
      c.globalAlpha = focal ? 1 : .82;
      c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2);
      c.fillStyle = colourFor(team?.jersey_color || '#9fb3c0', q.detected ? 1 : .45);
      c.fill();
      c.lineWidth = focal ? 2.5 : 1.5;
      c.strokeStyle = q.detected ? 'rgba(5,8,10,.9)' : 'rgba(233,239,243,.9)';
      if (!q.detected) c.setLineDash([3, 2]);
      c.stroke(); c.setLineDash([]);
      if (focal) {
        c.beginPath(); c.arc(x, y, r + 4, 0, Math.PI * 2);
        c.strokeStyle = id === defenderId ? css('--pose') : 'rgba(233,239,243,.9)'; c.lineWidth = 2; c.stroke();
      }
      if (scale > 7 && info.number != null) {
        c.fillStyle = colourFor(team?.number_color || '#000000', q.detected ? 1 : .8);
        c.font = `700 ${Math.round(r * 1.05)}px ${css('--font')}`; c.textAlign = 'center'; c.textBaseline = 'middle';
        c.fillText(String(info.number), x, y + .5);
      }
      c.restore();
    }
    this.positions = pos;
  }

  /** Draws the ball, growing it and offsetting a shadow as its height z (m) rises toward 3 m. */
  drawBall(c, {p}, ball) {
    const [x, y] = p(ball.x, ball.y);
    const lift = clamp((ball.z || 0) / 3, 0, 1);
    c.save();
    if (lift > .05) {
      c.fillStyle = 'rgba(0,0,0,.35)';
      c.beginPath();
      c.ellipse(x + 4 * lift, y + 4 * lift, 4, 2.5, 0, 0, Math.PI * 2);
      c.fill();
    }
    c.beginPath(); c.arc(x, y, 4 + 2 * lift, 0, Math.PI * 2);
    c.fillStyle = '#ffffff'; c.fill(); c.lineWidth = 1.5; c.strokeStyle = '#05080a'; c.stroke();
    c.restore();
  }

  /** Draws the torso facing wedge, head ray and Compare turn arc; with no torso angle, a missing/unresolved tag. */
  drawFacing(c, {p, scale}, me, focal) {
    this.turnLabel = null;
    this.wedge = null;
    const [x, y] = p(me.x, me.y);
    const f = focal?.facing;
    if (!f || f.torso_deg == null) {
      c.save();
      c.font = `600 10px ${css('--font')}`; c.textAlign = 'center';
      const label = f?.status === 'missing' || !f ? 'no measured pose' : 'facing unresolved';
      const tw = c.measureText(label).width + 10;
      c.fillStyle = 'rgba(10,15,19,.85)'; c.fillRect(x - tw / 2, y + 16, tw, 16);
      c.fillStyle = css('--caution'); c.fillText(label, x, y + 27);
      c.restore();
      return;
    }
    const a = f.torso_deg * Math.PI / 180;
    const len = clamp(5 * scale, 30, 70), half = 25 * Math.PI / 180;
    this.wedge = {x, y, a, len};
    const pose = css('--pose');
    c.save();
    // Screen y is flipped, so pitch angles turn clockwise on screen.
    c.beginPath(); c.moveTo(x, y);
    c.arc(x, y, len, -a - half, -a + half);
    c.closePath();
    const g = c.createRadialGradient(x, y, 2, x, y, len);
    g.addColorStop(0, colourFor(pose, .62)); g.addColorStop(1, colourFor(pose, .1));
    c.fillStyle = g; c.fill();
    c.strokeStyle = colourFor(pose, .55); c.lineWidth = 1; c.stroke();
    c.strokeStyle = colourFor(pose, 1); c.lineWidth = 3;
    c.beginPath(); c.moveTo(x, y); c.lineTo(x + Math.cos(a) * len, y - Math.sin(a) * len); c.stroke();
    const tip = [x + Math.cos(a) * len, y - Math.sin(a) * len];
    c.beginPath(); c.moveTo(tip[0], tip[1]);
    c.lineTo(tip[0] - Math.cos(a - .45) * 9, tip[1] + Math.sin(a - .45) * 9);
    c.lineTo(tip[0] - Math.cos(a + .45) * 9, tip[1] + Math.sin(a + .45) * 9);
    c.closePath(); c.fillStyle = colourFor(pose, 1); c.fill();
    if (this.scene.step === 'compare' && focal.cover_point && focal.facing_offset_deg != null) {
      // Turn the model charges: from torso facing to the direction of the cover point.
      const b2 = Math.atan2(focal.cover_point[1] - me.y, focal.cover_point[0] - me.x);
      let delta = ((b2 - a + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
      const rr = len * .55;
      c.strokeStyle = 'rgba(233,239,243,.85)'; c.lineWidth = 1.5; c.setLineDash([2, 3]);
      c.beginPath(); c.arc(x, y, rr, -a, -(a + delta), delta > 0); c.stroke(); c.setLineDash([]);
      const mid = a + delta / 2;
      const label = `turn ${Math.round(focal.facing_offset_deg)}°`;
      c.font = `650 11px ${css('--font')}`;
      const tw = c.measureText(label).width + 10;
      const lx = x + Math.cos(mid) * (rr + 16), ly = y - Math.sin(mid) * (rr + 16);
      c.fillStyle = 'rgba(10,15,19,.88)'; c.beginPath(); c.roundRect(lx - tw / 2, ly - 9, tw, 18, 4); c.fill();
      c.fillStyle = '#e9eff3'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(label, lx, ly);
      this.turnLabel = [lx, ly, tw];
    }
    if (f.head_deg != null) {
      const hd = f.head_deg * Math.PI / 180;
      c.strokeStyle = 'rgba(233,239,243,.9)'; c.lineWidth = 1.5; c.setLineDash([3, 3]);
      c.beginPath(); c.moveTo(x, y); c.lineTo(x + Math.cos(hd) * len * .62, y - Math.sin(hd) * len * .62); c.stroke();
      c.setLineDash([]);
    }
    c.restore();
  }

  /** Places defender and carrier name pills clear of overlaps and the facing wedge, plus the cover-point label. */
  drawLabels(c, {p}, pos, defenderId, carrierId, focal) {
    const placed = [];
    this.labelBoxes = placed;
    const facing = focal?.facing?.torso_deg;
    for (const [id, role] of [[defenderId, 'defender'], [carrierId, 'carrier']]) {
      const q = pos.get(id);
      if (!q) continue;
      const name = this.bundle.players?.[String(id)]?.short_name || '';
      const [x, y] = p(q.x, q.y);
      c.save();
      c.font = `650 12px ${css('--font')}`;
      const tw = c.measureText(name).width + 14;
      // Candidate centres: above, below, right, left. The defender label avoids its facing wedge.
      const candidates = [[x, y - 27], [x, y + 29], [x + tw / 2 + 16, y], [x - tw / 2 - 16, y]];
      if (role === 'defender' && facing != null && this.scene.step !== 'observe' && this.scene.step !== 'understand') {
        const a = facing * Math.PI / 180;
        candidates.sort((u, v) =>
          ((u[0] - x) * Math.cos(a) - (u[1] - y) * Math.sin(a))
          - ((v[0] - x) * Math.cos(a) - (v[1] - y) * Math.sin(a)));
      }
      /** True when a pill centred at (lx, ly) would overlap a placed pill, the facing wedge or the turn label. */
      const overlaps = ([lx, ly]) => placed.some(
        ([px, py, pw]) => Math.abs(px - lx) < (pw + tw) / 2 + 4 && Math.abs(py - ly) < 22
      )
        || this.inWedge(lx, ly, tw);
      const [lx, ly] = candidates.find(cand => !overlaps(cand)) || candidates[0];
      placed.push([lx, ly, tw]);
      c.fillStyle = role === 'defender' ? 'rgba(42,26,66,.95)' : 'rgba(20,28,34,.95)';
      c.strokeStyle = role === 'defender' ? css('--pose') : 'rgba(233,239,243,.7)';
      c.lineWidth = 1;
      c.beginPath(); c.roundRect(lx - tw / 2, ly - 10, tw, 20, 10); c.fill(); c.stroke();
      c.fillStyle = '#e9eff3'; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillText(name, lx, ly);
      c.restore();
    }
    if (this.coverLabel) {
      const [x, y] = this.coverLabel;
      c.save();
      c.font = `600 11px ${css('--font')}`;
      const tw = c.measureText('cover point').width + 8;
      const spots = [[x + tw / 2 + 10, y], [x - tw / 2 - 10, y], [x, y + 18], [x, y - 18]];
      const free = spots.find(([lx, ly]) =>
        !placed.some(([px, py, pw]) => Math.abs(px - lx) < (pw + tw) / 2 + 2 && Math.abs(py - ly) < 20)
        && !this.inWedge(lx, ly, tw)) || spots[0];
      c.fillStyle = 'rgba(10,15,19,.8)'; c.beginPath(); c.roundRect(free[0] - tw / 2, free[1] - 8, tw, 16, 3); c.fill();
      c.fillStyle = 'rgba(233,239,243,.92)'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText('cover point', free[0], free[1]);
      c.restore();
    }
  }

  /** True when a label box centred at (lx, ly) would cover the facing wedge or the turn label. */
  inWedge(lx, ly, tw) {
    const t = this.turnLabel;
    if (t && Math.abs(t[0] - lx) < (t[2] + tw) / 2 + 4 && Math.abs(t[1] - ly) < 22) return true;
    const w = this.wedge;
    if (!w) return false;
    for (const k of [0.35, 0.7, 1]) {
      const px = w.x + Math.cos(w.a) * w.len * k, py = w.y - Math.sin(w.a) * w.len * k;
      if (Math.abs(px - lx) < tw / 2 + 4 && Math.abs(py - ly) < 14) return true;
    }
    return false;
  }

  /** Draws up to three event callouts near their players, visible from 250 ms before to 1.6 s after each event. */
  drawAnnotations(c, {p, w}, pos, t) {
    // Fade in over the 250 ms before the event so a step that focuses on the event time shows its callout.
    const visible = this.annotations.filter(a => t >= a.t - 250 && t <= a.t + ANNOTATION_MS).slice(-3);
    visible.forEach((a, k) => {
      const q = pos.get(a.player);
      if (!q) return;
      const alpha = this.reducedMotion
        ? 1
        : clamp((t - a.t + 250) / 250, 0, 1) * clamp((a.t + ANNOTATION_MS - t) / 300, 0, 1);
      const [x, y] = p(q.x, q.y);
      c.save();
      c.globalAlpha = alpha;
      c.font = `650 12px ${css('--font')}`;
      const tw = c.measureText(a.text).width + 16;
      // Candidate boxes (left edge, centre y) around the player; skip ones covering a name pill.
      const hits = ([bx0, by0]) => (this.labelBoxes || []).some(([lx, ly, lw]) =>
        Math.abs((bx0 + tw / 2) - lx) < (tw + lw) / 2 + 4 && Math.abs(by0 - ly) < 22);
      const spots = [
        [x + 18, y + 22 + k * 24],
        [x - tw - 18, y + 22 + k * 24],
        [x + 18, y - 44 - k * 24],
        [x - tw - 18, y - 44 - k * 24]
      ]
        .map(([bx0, by0]) => [clamp(bx0, 8, w - tw - 8), by0]);
      const [bx, by] = spots.find(spot => !hits(spot)) || spots[0];
      c.strokeStyle = 'rgba(255,255,255,.6)'; c.lineWidth = 1;
      c.beginPath(); c.moveTo(x, y); c.lineTo(bx, by); c.stroke();
      c.fillStyle = a.kind === 'shot' ? css('--caution') : '#ffffff';
      c.beginPath(); c.roundRect(bx, by - 10, tw, 20, 4); c.fill();
      c.fillStyle = '#05080a'; c.textBaseline = 'middle'; c.textAlign = 'left';
      c.fillText(a.text, bx + 8, by);
      c.restore();
    });
  }

  /** Draws the 10 m scale bar bottom-left and, when known, the carrier team's attacking direction bottom-right. */
  drawScale(c, {h, scale}) {
    const len = 10 * scale;
    c.save();
    c.strokeStyle = 'rgba(233,239,243,.7)'; c.lineWidth = 1.5;
    c.beginPath();
    c.moveTo(14, h - 14);
    c.lineTo(14 + len, h - 14);
    c.moveTo(14, h - 18);
    c.lineTo(14, h - 10);
    c.moveTo(14 + len, h - 18);
    c.lineTo(14 + len, h - 10);
    c.stroke();
    c.fillStyle = 'rgba(233,239,243,.8)'; c.font = `600 10px ${css('--font')}`; c.textAlign = 'left';
    c.fillText('10 m', 18 + len, h - 10);
    const side = this.bundle?.actors?.defender_attacking_side;
    const team = this.bundle?.actors?.carrier?.team_short;
    if (side && team) {
      const sign = side === 'left_to_right' ? -1 : 1;  // the carrier's team attacks the other way
      const label = `${team} attack ${sign > 0 ? '→' : '←'}`;
      c.textAlign = 'right';
      c.fillText(label, this.canvas.getBoundingClientRect().width - 14, h - 10);
    }
    c.restore();
  }
}
