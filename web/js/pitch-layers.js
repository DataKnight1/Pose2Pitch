/* Pitch surfaces drawn in place of the grass: expected threat and space control, flat or in relief. */
import * as THREE from './vendor/three.module.min.js';
import {lineMap} from './stadium.js';

export const SURFACES = ['grass', 'threat', 'space'];
const MAX_GAP_MS = 800;
const MORPH_MS = 420;
const GROUND = .17;
// Kept below head height (players are about 1.8 m), so the squares never hide the play.
const RELIEF_M = {threat: 1.5, space: .9};
// Shaded columns need brighter colours than flat squares to read as the same scale.
const RELIEF_GAIN = 1.1;
const EMPTY = new THREE.Color('#0d3a2c');
// Lightness rises with the value, so the order survives without colour vision.
const RAMP = [[0, '#0f4433'], [.3, '#2f7d4c'], [.55, '#9db843'], [.78, '#ffd23f'], [1, '#fff3c4']]
  .map(([at, hex]) => [at, new THREE.Color(hex)]);

/** Colour of a 0 to 1 level on the threat scale. */
export function threatColour(level, target = new THREE.Color()) {
  const top = RAMP.findIndex(([at]) => at >= level);
  if (top <= 0) return target.copy(RAMP[top < 0 ? RAMP.length - 1 : 0][1]);
  const [a, from] = RAMP[top - 1], [b, to] = RAMP[top];
  return target.lerpColors(from, to, (level - a) / (b - a));
}

/** CSS gradient of the threat scale for the legend. */
export const threatGradient = () =>
  `linear-gradient(90deg, ${RAMP.map(([at, colour]) => `#${colour.getHexString()} ${at * 100}%`).join(', ')})`;

/** The grid is symmetric, so turning the attack around is a reversal of its cells. */
export const orient = (cells, sign) => sign === -1 ? [...cells].reverse() : cells;

/** Control grid at a playback clock, blended between two samples of one possession. Gaps stay empty. */
export function controlAt(frames, clock) {
  let index = -1;
  for (let i = 0; i < (frames?.length || 0) && frames[i].clock_ms <= clock; i++) index = i;
  const frame = frames?.[index], next = frames?.[index + 1];
  if (!frame?.control || clock - frame.clock_ms > MAX_GAP_MS) return null;
  const span = next ? next.clock_ms - frame.clock_ms : 0;
  if (!next?.control || next.attacking_side !== frame.attacking_side
    || next.attack_sign !== frame.attack_sign || span <= 0 || span > MAX_GAP_MS) return frame;
  const ratio = (clock - frame.clock_ms) / span;
  return {...frame, control: frame.control.map((value, i) => {
    if (frame.reachable?.[i] === false || next.reachable?.[i] === false) return value;
    return value + ratio * (next.control[i] - value);
  })};
}

/**
 * Level, height and side of every cell. Threat: both height and colour reflect reachable threat.
 * Only the historical grid needs to turn. Space: colour is the side that arrives first, height is how clearly.
 */
export function surfaceCells(mode, {surface, control}) {
  const sign = control?.attack_sign;
  if (!control?.control) return null;
  if (mode === 'space') {
    return control.control.map((percent, i) => {
      if (control.reachable?.[i] === false || !Number.isFinite(percent)) return null;
      const lead = Math.abs(percent - 50) / 50;
      const other = control.attacking_side === 'home' ? 'away' : 'home';
      return {level: lead, height: lead, side: percent >= 50 ? control.attacking_side : other};
    }) || null;
  }
  if (mode !== 'threat' || !surface?.maximum || !sign) return null;
  return orient(surface.cells, sign).map((value, i) => {
    const share = control.control[i];
    if (value == null || !Number.isFinite(share) || control.reachable?.[i] === false) return null;
    const level = Math.sqrt(Math.max(0, value * share / 100 / surface.maximum));
    return {level, height: level};
  });
}

/** Reject the old team's model as soon as the live tracking sample changes possession. */
export function alignedControl(grid, ball) {
  const side = ball?.possession_group?.replace(/ team$/, '');
  if (!Number.isFinite(ball?.x) || !Number.isFinite(ball?.y) || !side || side !== grid?.attacking_side) return null;
  return grid;
}

/** Colour of one cell on its scale. A cell without a value keeps the empty colour. */
function cellColour(mode, cell, sides, target = new THREE.Color()) {
  if (!cell) return target.copy(EMPTY);
  if (mode === 'threat') return threatColour(cell.level, target);
  return target.copy(EMPTY).lerp(sides[cell.side], .68 * cell.level);
}

/** The same squares for the 2D map: grid size and one CSS colour per cell. */
export function flatSquares(mode, cells, {columns, rows}, colours) {
  const sides = {home: new THREE.Color(colours.home), away: new THREE.Color(colours.away)};
  const colour = new THREE.Color();
  return {columns, rows, colours: Array.from({length: columns * rows},
    (_, i) => `#${cellColour(mode, cells?.[i], sides, colour).getHexString()}`)};
}

/** One instanced block per grid cell, owned by a Match3D scene that also disposes it. */
export class PitchLayers {
  /** Prepare hidden blocks. Geometry follows the pitch size of the loaded match. */
  constructor(owner, {columns, rows}) {
    this.owner = owner;
    this.columns = columns;
    this.rows = rows;
    this.mode = 'grass';
    this.relief = false;
    const count = columns * rows;
    this.group = new THREE.Group();
    this.group.visible = false;
    this.flat = owner.material(new THREE.MeshBasicMaterial());
    this.solid = owner.material(new THREE.MeshLambertMaterial({transparent: true, opacity: .5, depthWrite: false}));
    this.blocks = new THREE.InstancedMesh(owner.geometry(new THREE.BoxGeometry(1, 1, 1)), this.flat, count);
    this.blocks.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.blocks.frustumCulled = false;
    const plane = owner.geometry(new THREE.PlaneGeometry(1, 1));
    this.base = new THREE.Mesh(plane, owner.material(new THREE.MeshBasicMaterial({color: '#06231a'})));
    this.lineMaterial = owner.material(new THREE.MeshBasicMaterial({transparent: true, depthWrite: false}));
    this.lines = new THREE.Mesh(plane, this.lineMaterial);
    for (const sheet of [this.base, this.lines]) sheet.rotation.x = -Math.PI / 2;
    this.base.position.y = .05;
    this.lines.position.y = GROUND;
    this.group.add(this.base, this.blocks, this.lines);
    owner.scene.add(this.group);
    this.height = new Float32Array(count);
    this.from = new Float32Array(count);
    this.start = null;
    this.colours = Array.from({length: count}, () => EMPTY.clone());
    this.target = new THREE.Color();
    this.place = new THREE.Object3D();
    this.sides = {home: new THREE.Color('#69b9ef'), away: new THREE.Color('#f4f6ec')};
  }

  /** Fit the blocks and painted lines to this pitch, and use the kit colours of this match. */
  fit(length, width, colours) {
    this.sides.home.set(colours.home);
    this.sides.away.set(colours.away);
    if (this.length === length && this.width === width) return;
    this.length = length;
    this.width = width;
    this.base.scale.set(length + 1, width + 1, 1);
    this.lines.scale.set(length + 1, width + 1, 1);
    this.lineMaterial.map?.dispose();
    this.lineMaterial.map = lineMap(length, width);
    this.lineMaterial.needsUpdate = true;
  }

  /** Choose what covers the pitch. Rings and shadows then sit on the blocks instead of inside them. */
  set(mode, relief, animate = false) {
    this.from.set(this.height);
    this.waiting = false;
    this.start = animate && mode !== 'grass' && (relief || this.relief) ? performance.now() : null;
    this.mode = SURFACES.includes(mode) ? mode : 'grass';
    this.relief = relief;
    this.group.visible = this.mode !== 'grass';
    if (!this.group.visible) this.height.fill(0);
    this.blocks.material = relief || this.start != null ? this.solid : this.flat;
    this.owner.groundHeight = this.group.visible ? GROUND : 0;
    const low = this.group.visible;
    if (this.owner.lowAngle !== low) {
      this.owner.lowAngle = low;
      this.owner.needsFit ||= this.owner.cameraMode === 'broadcast';
    }
  }

  /** Ease a style change even while paused. Playback already interpolates within one possession. */
  draw(cells, now = performance.now(), reducedMotion = false) {
    if (!this.group.visible) return;
    // On a slow request clear stale geometry, then start the lift with the first usable grid.
    if (reducedMotion) {
      this.waiting = false;
      this.start = null;
    } else if (!cells && this.start != null) {
      this.waiting = this.relief;
      this.from.fill(0);
      this.start = null;
    } else if (cells && this.waiting) {
      this.waiting = false;
      this.start = now;
    }
    const t = this.start == null ? 1 : Math.min(1, Math.max(0, (now - this.start) / MORPH_MS));
    const amount = t * t * (3 - 2 * t);
    if (t === 1) {
      this.start = null;
      this.blocks.material = this.relief ? this.solid : this.flat;
    }
    const dx = this.length / this.columns, dz = this.width / this.rows;
    this.place.rotation.set(0, 0, 0);
    for (let i = 0; i < this.height.length; i++) {
      const cell = cells?.[i];
      cellColour(this.mode, cell, this.sides, this.target);
      if (this.relief) this.target.multiplyScalar(RELIEF_GAIN);
      this.colours[i].copy(this.target);
      const height = this.relief && cell ? cell.height * RELIEF_M[this.mode] : 0;
      this.height[i] = cell ? this.from[i] + (height - this.from[i]) * amount : 0;
      const column = i % this.columns, row = Math.floor(i / this.columns), tall = .08 + this.height[i];
      this.place.position.set((column + .5) * dx - this.length / 2, .06 + tall / 2, this.width / 2 - (row + .5) * dz);
      this.place.scale.set(dx - .22, tall, dz - .22);
      this.place.updateMatrix();
      this.blocks.setMatrixAt(i, this.place.matrix);
      this.blocks.setColorAt(i, this.colours[i]);
    }
    this.blocks.instanceMatrix.needsUpdate = true;
    this.blocks.instanceColor.needsUpdate = true;
  }

  /** Free the buffers that the scene's geometry and material lists do not hold. */
  dispose() {
    this.lineMaterial.map?.dispose();
    this.blocks.dispose();
    this.group.removeFromParent();
  }
}
