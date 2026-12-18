/* Models drawn into the 3D match while it plays: passes that fly with their threat, and the selected player's reach. */
import * as THREE from './vendor/three.module.min.js';
import {clockOf, frameAt} from './playback.js';

const FIELDS = ['clock_ms', 'side', 'passer_id', 'target_id', 'completed', 'threat', 'start_x', 'start_y', 'end_x',
  'end_y'];
const BALL_MPS = 16;
const HOLD_MS = 1100;
const FADE_MS = 450;
const SEGMENTS = 48;
const TOP_THREAT = .2;
const LOW = new THREE.Color('#f4f6ec');
const MID = new THREE.Color('#ffd23f');
const HIGH = new THREE.Color('#ff5a36');
const LOST = new THREE.Color('#8fa39a');
// Causal least-squares velocity over 400 ms with a complete window, as kinematics_v1 (docs/methods-and-metrics.md).
const WINDOW_MS = 400;
const STEP_MS = 100;
// Flat marks lie on the grass; a depth offset keeps them from flickering through it at a distance.
const ON_GROUND = {depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -4,
  polygonOffsetUnits: -4};

/** Colour of a pass: pale for little threat, yellow, then red for the most dangerous passes. */
export function threatColour(threat) {
  if (!Number.isFinite(threat)) return LOW.clone();
  const share = Math.sqrt(Math.min(Math.max(threat, 0), TOP_THREAT) / TOP_THREAT);
  return share < .5 ? LOW.clone().lerp(MID, share * 2) : MID.clone().lerp(HIGH, share * 2 - 1);
}

/** Passes as objects, in time order, from the compact rows of the passes endpoint. */
export function readPasses(document) {
  const fields = document?.fields || FIELDS;
  return (document?.passes || []).map(row => Object.fromEntries(fields.map((name, i) => [name, row[i]])));
}

/** How long the ball is shown in the air: distance at a typical pass speed, kept between 0.35 and 1.6 s. */
export function flightMs(pass) {
  const metres = Math.hypot(pass.end_x - pass.start_x, pass.end_y - pass.start_y);
  return Math.min(1600, Math.max(350, metres / BALL_MPS * 1000));
}

/** Passes on screen at a clock: released, and not yet faded after landing. */
export function activePasses(passes, clock) {
  const shown = [];
  for (let i = passes.length - 1; i >= 0; i -= 1) {
    const pass = passes[i];
    if (pass.clock_ms > clock) continue;
    if (clock - pass.clock_ms > 1600 + HOLD_MS) break;
    if (clock - pass.clock_ms <= flightMs(pass) + HOLD_MS) shown.push(pass);
  }
  return shown;
}

/**
 * Velocity of one player from the five tracking samples of the last 400 ms, or null when one is missing.
 * The same causal least-squares slope as kinematics_v1, so the reach ring uses the validated inputs.
 */
export function causalVelocity(frames, playerId, clock) {
  const end = frameAt(frames, clock);
  if (end < 0) return null;
  const last = clockOf(frames[end]);
  const points = [];
  for (let i = end; i >= 0 && last - clockOf(frames[i]) <= WINDOW_MS; i -= 1) {
    const player = frames[i].players?.find(p => p.player_id === playerId);
    if (player && Number.isFinite(player.x) && Number.isFinite(player.y)) points.push([clockOf(frames[i]), player]);
  }
  if (points.length !== WINDOW_MS / STEP_MS + 1) return null;
  const mean = points.reduce((sum, [t]) => sum + t, 0) / points.length;
  let spread = 0, vx = 0, vy = 0;
  for (const [t, p] of points) {
    const offset = (t - mean) / 1000;
    spread += offset * offset;
    vx += offset * p.x;
    vy += offset * p.y;
  }
  const [, now] = points[0];
  return spread > 0 ? {x: now.x, y: now.y, vx: vx / spread, vy: vy / spread} : null;
}

/** Centre and radius of the one-second reach (reach_xy_v1 with the calibrated display parameters). */
export function reachDisk(state, reach) {
  const horizon = reach.horizon_s, tau = Math.min(horizon, reach.reaction_s), rest = horizon - tau;
  const beta = reach.max_accel_mps2 / reach.max_speed_mps;
  const drift = (1 - Math.exp(-beta * rest)) / beta;
  return {x: state.x + state.vx * (tau + drift), y: state.y + state.vy * (tau + drift),
    radius: reach.max_speed_mps * (rest - drift)};
}

/** Pass arcs and the reach ring inside a Match3D scene, plus their labels on its 2D layer. */
export class ModelMarks {
  /** Build the shared reach ring. Arcs are made when their pass starts and released when it fades. */
  constructor(owner) {
    this.owner = owner;
    this.group = new THREE.Group();
    owner.scene.add(this.group);
    this.arcs = new Map();
    this.labels = [];
    this.ringMaterial = new THREE.MeshBasicMaterial({color: '#ffd23f', transparent: true, opacity: .9, ...ON_GROUND});
    this.fillMaterial = new THREE.MeshBasicMaterial({color: '#ffd23f', transparent: true, opacity: .13, ...ON_GROUND});
    this.ring = new THREE.Mesh(new THREE.RingGeometry(.94, 1, 72), this.ringMaterial);
    this.fill = new THREE.Mesh(new THREE.CircleGeometry(1, 72), this.fillMaterial);
    for (const mesh of [this.ring, this.fill]) {
      mesh.rotation.x = -Math.PI / 2;
      mesh.visible = false;
      mesh.renderOrder = 3;
      this.group.add(mesh);
    }
    this.coverMaterial = new THREE.MeshBasicMaterial({color: '#4cc9f0', transparent: true, opacity: .95, ...ON_GROUND});
    this.cover = new THREE.Mesh(new THREE.RingGeometry(.55, .85, 40), this.coverMaterial);
    this.cover.rotation.x = -Math.PI / 2;
    this.cover.visible = false;
    this.cover.renderOrder = 4;
    this.group.add(this.cover);
    this.passes = [];
    this.reachAt = null;
    this.warm();
  }

  /** Compile the arc and ring shaders now, so the first pass does not stall a frame while playing. */
  warm() {
    const renderer = this.owner.renderer, camera = this.owner.camera;
    if (!renderer || !camera) return;
    const arc = this.build({start_x: 0, start_y: 0, end_x: 10, end_y: 0, completed: true, threat: .05}, 0);
    for (const mesh of [this.ring, this.fill]) mesh.visible = true;
    try { renderer.compile(this.owner.scene, camera); }
    finally {
      for (const mesh of [this.ring, this.fill]) mesh.visible = false;
      this.release(arc);
    }
  }

  /** Use the passes of the loaded match. */
  setPasses(document) {
    this.passes = readPasses(document);
    this.clear();
  }

  /** Place every mark for this moment. */
  update({clock, frames, selectedId, showPasses, showReach, reach, height = 0, duel = null}) {
    this.labels = [];
    this.drawDuel(duel, height);
    this.drawPasses(showPasses ? activePasses(this.passes, clock) : [], clock, height);
    let disk = null;
    if (showReach && reach) {
      if (window.posePackage) disk = frames[frameAt(frames, clock)]?.disks?.get(selectedId);
      else {
        const state = causalVelocity(frames, selectedId, clock);
        if (state) disk = reachDisk(state, reach);
      }
    }
    this.drawReach(disk, height);
  }

  /** A duel in a coach's words over the players, and the defender's goal-side cover point on the grass. */
  drawDuel(duel, height) {
    this.cover.visible = Boolean(duel?.cover);
    if (duel?.cover) {
      const [x, y] = duel.cover;
      this.cover.position.set(x, height + .2, -y);
      this.labels.push({position: new THREE.Vector3(x, height + .4, -y), fade: 1, colour: '#4cc9f0', text: 'Cover point'});
    }
    for (const label of duel?.labels || []) {
      this.labels.push({position: new THREE.Vector3(label.x, height + 2.6, -label.y), fade: 1, colour: label.colour,
        text: label.text});
    }
  }

  /** Grow each arc with the flight of the ball, hold it on landing, then fade it. */
  drawPasses(active, clock, height) {
    const keep = new Set(active);
    for (const [pass, arc] of this.arcs) if (!keep.has(pass)) { this.release(arc); this.arcs.delete(pass); }
    for (const pass of active) {
      const arc = this.arcs.get(pass) || this.build(pass, height);
      this.arcs.set(pass, arc);
      const elapsed = clock - pass.clock_ms, flight = flightMs(pass);
      const grown = Math.min(1, elapsed / flight);
      arc.mesh.geometry.setDrawRange(0, Math.ceil(grown * SEGMENTS) * arc.perSegment);
      const fade = Math.min(1, Math.max(0, (flight + HOLD_MS - elapsed) / FADE_MS));
      arc.material.opacity = .95 * fade;
      arc.marker.visible = grown >= 1;
      arc.markerMaterial.opacity = .9 * fade;
      if (grown >= 1 && fade > .15) {
        this.labels.push({position: arc.end, fade, colour: `#${arc.colour.getHexString()}`,
          text: !pass.completed ? 'Pass lost' : Number.isFinite(pass.threat) ? `+${pass.threat.toFixed(3)} xT` : 'Pass'});
      }
    }
  }

  /** One arc from the passer to where the pass ends, raised with its length, and a ring where it lands. */
  build(pass, height) {
    const ground = height + .25;
    const start = new THREE.Vector3(pass.start_x, ground, -pass.start_y);
    const end = new THREE.Vector3(pass.end_x, ground, -pass.end_y);
    const lift = Math.min(8, .14 * start.distanceTo(end) + 1.2);
    const middle = start.clone().lerp(end, .5).setY(ground + lift);
    const colour = pass.completed ? threatColour(pass.threat) : LOST.clone();
    const material = new THREE.MeshBasicMaterial({color: colour, transparent: true, depthWrite: false});
    const geometry = new THREE.TubeGeometry(new THREE.QuadraticBezierCurve3(start, middle, end), SEGMENTS, .34, 8);
    const mesh = new THREE.Mesh(geometry, material);
    const markerMaterial = new THREE.MeshBasicMaterial({color: colour, transparent: true, ...ON_GROUND});
    const marker = new THREE.Mesh(new THREE.RingGeometry(1.1, 1.9, 48), markerMaterial);
    marker.rotation.x = -Math.PI / 2;
    marker.position.set(end.x, height + .2, end.z);
    mesh.renderOrder = marker.renderOrder = 4;
    this.group.add(mesh, marker);
    return {mesh, material, marker, markerMaterial, colour, end: end.clone().setY(ground + .6),
      perSegment: geometry.index.count / SEGMENTS};
  }

  /** The disk of positions the selected player can reach in one second; hidden without a full velocity window. */
  drawReach(disk, height) {
    const shown = Boolean(disk && Number.isFinite(disk.radius) && disk.radius > 0);
    this.ring.visible = this.fill.visible = shown;
    this.reachAt = shown ? disk : null;
    if (!shown) return;
    for (const mesh of [this.ring, this.fill]) {
      mesh.position.set(disk.x, height + .2, -disk.y);
      mesh.scale.setScalar(disk.radius);
    }
    this.labels.push({position: new THREE.Vector3(disk.x, height + .3, -disk.y - disk.radius), fade: 1,
      colour: '#ffd23f', text: '1 s reach'});
  }

  /**
   * Labels of the marks, drawn over the 3D image by Match3D. A label that would cover a player's label moves below
   * it, and is left out if that place is taken too.
   */
  paint(context, project, occupied = []) {
    context.font = '700 12px Archivo, system-ui, sans-serif';
    context.textBaseline = 'middle';
    /** Whether a label box would cover one already drawn. */
    const overlaps = box => occupied.some(b => box.x < b.x + b.w && box.x + box.w > b.x && box.y < b.y + b.h
      && box.y + box.h > b.y);
    for (const label of this.labels) {
      const screen = project(label.position);
      if (!screen) continue;
      const width = context.measureText(label.text).width + 12;
      let box = {x: screen.x - width / 2, y: screen.y - 26, w: width, h: 20};
      if (overlaps(box)) box = {...box, y: box.y + 24};
      if (overlaps(box)) continue;
      occupied.push(box);
      context.globalAlpha = label.fade;
      context.fillStyle = label.colour;
      context.beginPath();
      context.roundRect(box.x, box.y, box.w, box.h, 6);
      context.fill();
      context.fillStyle = '#062019';
      context.fillText(label.text, box.x + 6, box.y + 10);
      context.globalAlpha = 1;
    }
  }

  /** Free one arc. */
  release(arc) {
    this.group.remove(arc.mesh, arc.marker);
    arc.mesh.geometry.dispose();
    arc.marker.geometry.dispose();
    arc.material.dispose();
    arc.markerMaterial.dispose();
  }

  /** Remove every arc, for a seek or a new match. */
  clear() {
    for (const arc of this.arcs.values()) this.release(arc);
    this.arcs.clear();
    this.labels = [];
  }

  /** Free everything this object made. */
  dispose() {
    this.clear();
    this.owner.scene.remove(this.group);
    for (const mesh of [this.ring, this.fill, this.cover]) mesh.geometry.dispose();
    this.coverMaterial.dispose();
    this.ringMaterial.dispose();
    this.fillMaterial.dispose();
  }
}
