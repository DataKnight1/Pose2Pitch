import * as THREE from './vendor/three.module.min.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { playerName } from './identity.js';
import { MeasuredBody } from './measured-body.js';

/** True when value is a finite number (rejects null, NaN and infinities). */
const finite = value => typeof value === 'number' && Number.isFinite(value);
/** True when point has finite x and y pitch coordinates. */
const xy = point => finite(point?.x) && finite(point?.y);
const UP = new THREE.Vector3(0, 1, 0);
/** Marker colour for a speed in m/s (thresholds 3.5, 5.5 and 7); grey when speed is not finite. */
export const speedColor = speed => !finite(speed) ? '#8ea5b5' : speed >= 7 ? '#f05f65'
  : speed >= 5.5 ? '#f0c94a' : speed >= 3.5 ? '#4fd18b' : '#69b9ef';

/** Offscreen WebGL composed into the host's existing 2D canvas.
 * Call update even for 2d views to suspend controls and resize rendering.
 * Source pitch coordinates (x,y,z) map to Three.js (x,z,-y).
 */
export class Match3D {
  /**
   * Sets up the scene, lights, ball and a default 105 x 68 m pitch, an offscreen WebGL renderer with initially
   * disabled orbit controls (recording any failure), pointer and keyboard handlers, and a ResizeObserver.
   */
  constructor(canvas, onSelect) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.onSelect = onSelect;
    this.abort = new AbortController();
    this.originalTouchAction = canvas.style.touchAction;
    this.originalTabIndex = canvas.getAttribute('tabindex');
    this.originalAriaLabel = canvas.getAttribute('aria-label');
    this.active = false;
    this.disposed = false;
    this.cameraMode = 'broadcast';
    this.players = new Map();
    this.playerMap = new Map();
    this.teamMap = new Map();
    this.lastScreenPlayers = [];
    this.geometries = new Set();
    this.materials = new Set();
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#172723');
    this.camera = new THREE.PerspectiveCamera(42, 1, .1, 1600);
    this.scene.add(new THREE.HemisphereLight(0xf2fff9, 0x445044, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 2.5);
    sun.position.set(-35, 80, 45);
    this.scene.add(sun);
    this.pitch = new THREE.Group();
    this.scene.add(this.pitch);
    this.markerGeometry = this.geometry(new THREE.CylinderGeometry(.62, .9, .08, 16));
    this.ringGeometry = this.geometry(new THREE.RingGeometry(1.15, 1.35, 40));
    this.ball = new THREE.Mesh(this.geometry(new THREE.SphereGeometry(.32, 16, 12)),
      this.material(new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: .5 })));
    this.ball.visible = false;
    this.scene.add(this.ball);
    this.ballShadow = new THREE.Mesh(this.geometry(new THREE.CircleGeometry(.5, 24)),
      this.material(new THREE.MeshBasicMaterial({ color: '#091711', transparent: true, opacity: .55 })));
    this.ballShadow.rotation.x = -Math.PI / 2;
    this.ballShadow.visible = false;
    this.scene.add(this.ballShadow);
    this.buildPitch(105, 68);
    try {
      this.renderer = new THREE.WebGLRenderer({ antialias: true });
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.domElement.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        this.contextLost = true;
        this.canvas.dataset.matchRenderer = 'unavailable';
      }, { signal: this.abort.signal });
      this.renderer.domElement.addEventListener('webglcontextrestored', () => {
        this.contextLost = false;
        this.render();
      }, { signal: this.abort.signal });
      this.controls = new OrbitControls(this.camera, canvas);
      this.controls.enabled = false;
      this.controls.enableDamping = false;
      this.controls.minDistance = 5;
      this.controls.maxDistance = 900;
      this.controls.maxPolarAngle = Math.PI / 2 - .025;
      this.controls.screenSpacePanning = false;
      this.controls.rotateSpeed = .65;
      this.controls.zoomSpeed = .9;
      this.controls.addEventListener('change', () => this.render());
      this.controls.addEventListener('start', () => { this.cameraMode = 'free'; });
    } catch (error) {
      this.failure = error;
    }
    const options = { signal: this.abort.signal };
    canvas.addEventListener('pointerdown', event => {
      if (this.active) this.pointerStart = { x: event.clientX, y: event.clientY, id: event.pointerId, moved: false };
    }, options);
    canvas.addEventListener('pointermove', event => {
      if (this.pointerStart && Math.hypot(event.clientX - this.pointerStart.x, event.clientY - this.pointerStart.y) > 5)
        this.pointerStart.moved = true;
    }, options);
    canvas.addEventListener('pointercancel', () => { this.pointerStart = null; }, options);
    canvas.addEventListener('pointerup', event => this.pick(event), options);
    canvas.addEventListener('keydown', event => this.onKey(event), options);
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    this.resize();
  }

  /** Registers a geometry for disposal and returns it. */
  geometry(value) { this.geometries.add(value); return value; }
  /** Registers a material for disposal and returns it. */
  material(value) { this.materials.add(value); return value; }

  /** Replaces the pitch group for length x width metres: striped turf, regulation markings and goals with nets. */
  buildPitch(length, width) {
    // Pitch assets only change when metadata dimensions change.
    this.pitch.traverse(object => {
      if (object.geometry) { object.geometry.dispose(); this.geometries.delete(object.geometry); }
      if (object.material) { object.material.dispose(); this.materials.delete(object.material); }
    });
    this.pitch.clear();
    this.length = length;
    this.pitchWidth = width;
    /** Adds a flat coloured plane, w x h metres, centred at (x, z) and y metres above the ground. */
    const surface = (x, z, w, h, color, y = 0) => {
      const mesh = new THREE.Mesh(this.geometry(new THREE.PlaneGeometry(w, h)),
        this.material(new THREE.MeshStandardMaterial({ color, roughness: 1 })));
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(x, y, z);
      this.pitch.add(mesh);
    };
    surface(0, 0, 2000, 2000, '#244337', -.035);
    for (let i = 0; i < 14; i++)
      surface(-length / 2 + (i + .5) * length / 14, 0, length / 14, width, i % 2 ? '#356e43' : '#3b7748');
    const segments = [];
    /** Appends one line segment (two xyz endpoints) to the segment buffer. */
    const line = (a, b) => segments.push(...a, ...b);
    /** Appends segments joining consecutive points as an open polyline. */
    const path = points => points.slice(1).forEach((p, i) => line(points[i], p));
    /** Appends a closed ground-level rectangle spanning x1..x2 and z1..z2. */
    const box = (x1, x2, z1, z2) => path([[x1,.035,z1],[x2,.035,z1],[x2,.035,z2],[x1,.035,z2],[x1,.035,z1]]);
    /** Appends a 64-segment ground arc of radius r metres centred at (x, z), from start to end radians. */
    const arc = (x, z, r, start = 0, end = Math.PI * 2) => {
      const points = Array.from({ length: 65 }, (_, i) => {
        const a = start + (end - start) * i / 64;
        return [x + r * Math.cos(a), .04, z + r * Math.sin(a)];
      });
      path(points);
    };
    const l = length / 2, w = width / 2;
    box(-l, l, -w, w);
    line([0,.04,-w],[0,.04,w]);
    arc(0, 0, 9.15);
    arc(0, 0, .14);
    const d = Math.acos(5.5 / 9.15);
    for (const side of [-1, 1]) {
      box(side * l, side * (l - 16.5), -20.16, 20.16);
      box(side * l, side * (l - 5.5), -9.16, 9.16);
      arc(side * (l - 11), 0, .14);
      arc(side * (l - 11), 0, 9.15, side < 0 ? -d : Math.PI - d, side < 0 ? d : Math.PI + d);
      for (const edge of [-1, 1]) {
        const start = side < 0 ? (edge < 0 ? 0 : -Math.PI / 2) : (edge < 0 ? Math.PI / 2 : Math.PI);
        arc(side * l, edge * w, 1, start, start + Math.PI / 2);
      }
      // Regulation 7.32 x 2.44 m goal; net geometry stays behind the goal line.
      const x = side * l, back = x + side * 2;
      path([[x,0,-3.66],[x,2.44,-3.66],[x,2.44,3.66],[x,0,3.66]]);
      path([[x,2.44,-3.66],[back,2.44,-3.66],[back,2.44,3.66],[x,2.44,3.66]]);
      for (let z = -3.66; z <= 3.67; z += .61) {
        path([[x,2.44,z],[back,2.44,z],[back,0,z]]);
      }
      for (let y = 0; y <= 2.45; y += .61) {
        path([[x,y,-3.66],[back,y,-3.66],[back,y,3.66],[x,y,3.66]]);
      }
    }
    const geometry = this.geometry(new THREE.BufferGeometry());
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(segments, 3));
    this.pitch.add(new THREE.LineSegments(geometry,
      this.material(new THREE.LineBasicMaterial({ color: '#eef7e8', transparent: true, opacity: .83 }))));
  }

  /** Creates and caches a player's ground marker, selection ring and MeasuredBody, adding them to the scene. */
  createPlayer(id) {
    const group = new THREE.Group();
    const material = this.material(new THREE.MeshStandardMaterial({ roughness: .65, transparent: true }));
    const marker = new THREE.Mesh(this.markerGeometry, material);
    marker.position.y = .045;
    const ringMaterial = this.material(new THREE.MeshBasicMaterial({ color: '#65e1ff', side: THREE.DoubleSide }));
    const ring = new THREE.Mesh(this.ringGeometry, ringMaterial);
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = .055;
    group.add(marker, ring);
    this.scene.add(group);
    const body = new MeasuredBody(this);
    this.scene.add(body.group);
    const result = { id, group, marker, ring, material, ringMaterial, body };
    this.players.set(id, result);
    return result;
  }

  /**
   * Renders one tracking frame in the '3d' or 'pov' view: positions markers, ball and pose bodies, then fits or moves
   * the camera. Returns false without drawing for other views or when WebGL is unavailable, so the caller draws 2D.
   */
  update({ meta, frame, selectedId, snapshot, view = '3d', layer = 'tracking' } = {}) {
    if (this.disposed) return false;
    const previousView = this.view;
    this.view = view;
    this.active = (view === '3d' || view === 'pov') && Boolean(this.renderer && !this.failure && !this.contextLost && this.ctx);
    if (this.controls) this.controls.enabled = this.active && view === '3d';
    this.canvas.style.touchAction = this.active ? 'none' : this.originalTouchAction;
    if (!this.active) { this.lastScreenPlayers = []; return false; }
    this.canvas.tabIndex = 0;
    this.frame = frame;
    this.selectedId = selectedId == null ? null : Number(selectedId);
    this.snapshot = snapshot;
    this.layer = layer;
    if (meta !== this.meta) {
      this.meta = meta;
      this.playerMap = new Map((meta?.players || []).map(p => [Number(p.player_id), p]));
      this.teamMap = new Map((meta?.teams || []).map(t => [Number(t.team_id), t]));
      const length = finite(meta?.pitch_length) && meta.pitch_length > 40 ? meta.pitch_length : 105;
      const width = finite(meta?.pitch_width) && meta.pitch_width > 30 ? meta.pitch_width : 68;
      if (length !== this.length || width !== this.pitchWidth) { this.buildPitch(length, width); this.needsFit = true; }
    }
    this.selected = (frame?.players || []).find(p => Number(p.player_id) === this.selectedId && xy(p));
    for (const player of this.players.values()) { player.group.visible = false; player.body.group.visible = false; }
    for (const point of frame?.players || []) {
      if (!xy(point) || point.player_id == null) continue;
      const id = Number(point.player_id);
      const player = this.players.get(id) || this.createPlayer(id);
      const info = this.playerMap.get(id);
      const team = this.teamMap.get(Number(info?.team_id));
      const detected = point.is_detected !== false && point.is_detected !== 0;
      const carrier = frame?.ball?.possession_player_id != null && Number(frame.ball.possession_player_id) === id;
      const possessionTeam = Boolean(frame?.ball?.possession_group && frame.ball.possession_group === team?.side);
      const color = layer === 'speed' ? speedColor(point.speed_mps) : layer === 'detection' && !detected ? '#8da0ad'
        : /^#[\da-f]{3}([\da-f]{3})?$/i.test(team?.jersey_color || '') ? team.jersey_color : '#69b9ef';
      player.group.visible = true;
      player.group.position.set(point.x, 0, -point.y);
      player.marker.visible = true;
      player.material.color.set(color);
      player.color = color;
      player.material.opacity = detected ? 1 : .42;
      player.material.wireframe = !detected;
      player.ring.visible = id === this.selectedId || (layer === 'possession' && (carrier || possessionTeam));
      player.ringMaterial.color.set(id === this.selectedId ? '#65e1ff' : carrier ? '#f0c94a' : '#8ae7ad');
      player.ring.scale.setScalar(id === this.selectedId ? 1.3 : 1);
      player.point = point;
      player.info = info;
      player.detected = detected;
      player.carrier = carrier;
    }
    const ball = frame?.ball;
    this.ball.visible = xy(ball) && finite(ball.z);
    this.ballShadow.visible = xy(ball);
    if (this.ball.visible) this.ball.position.set(ball.x, ball.z, -ball.y);
    if (this.ballShadow.visible) this.ballShadow.position.set(ball.x, .045, -ball.y);
    this.updateSkeleton();
    this.resize();
    if (!this.fitted || this.needsFit || (previousView && previousView !== view && view === '3d')) this.resetCamera();
    if (view === 'pov') this.updatePOV();
    else if (this.cameraMode === 'follow' && this.selected) this.follow();
    return this.render();
  }

  /** Returns the snapshot only if it matches the selected player and frame period within 500 ms; otherwise null. */
  currentSnapshot() {
    const snap = this.snapshot;
    if (!snap || !this.selected) return null;
    const id = snap.player?.player_id ?? snap.player_id;
    if (id != null && Number(id) !== this.selectedId) return null;
    if (snap.period != null && snap.period !== this.frame?.period) return null;
    const time = snap.requested_timestamp_ms ?? snap.timestamp_ms;
    if (finite(time) && finite(this.frame?.timestamp_ms) && Math.abs(time - this.frame.timestamp_ms) > 500) return null;
    return snap;
  }

  /**
   * Updates each visible player body from the frame PoseBuffer (or the selected snapshot without one), shows the flat
   * marker when no body is drawn, and counts drawn, low/unknown-confidence and interpolated bodies.
   */
  updateSkeleton() {
    this.poseCount = 0; this.lowConfidenceCount = 0; this.unknownConfidenceCount = 0;
    this.interpolatedCount = 0; this.trackedCount = 0;
    for (const player of this.players.values()) {
      if (!player.group.visible) continue;
      this.trackedCount++;
      const sample = this.frame?.poseBuffer
        ? this.frame.poseBuffer.at(
          player.id,
          this.frame.period,
          this.frame.pose_timestamp_ms ?? this.frame.timestamp_ms
        )
        : player.id === this.selectedId ? this.currentSnapshot() : null;
      player.poseStatus = sample?.pose_status || (sample?.skeleton ? 'measured' : 'missing');
      const visible = player.body.update(sample, player.color);
      player.marker.visible = !visible;
      if (!visible) { player.poseStatus = 'missing'; continue; }
      this.poseCount++;
      if (player.body.lowConfidence) this.lowConfidenceCount++;
      if (player.body.unknownConfidence) this.unknownConfidenceCount++;
      if (sample?.pose_status === 'interpolated') this.interpolatedCount++;
    }
    this.canvas.dataset.poseCount = String(this.poseCount);
    this.canvas.dataset.poseMissing = String(this.trackedCount - this.poseCount);
  }

  /** Sets the camera mode (broadcast, top or follow), frames the whole pitch, follows if selected, and redraws. */
  resetCamera(mode = 'broadcast') {
    if (!this.controls || this.disposed) return;
    this.cameraMode = ['broadcast', 'top', 'follow'].includes(mode) ? mode : 'broadcast';
    this.camera.fov = 42;
    this.camera.updateProjectionMatrix();
    this.controls.target.set(0, 0, 0);
    const direction = this.cameraMode === 'top' ? new THREE.Vector3(0, 1, .0001) : new THREE.Vector3(.16, .92, 1.2);
    direction.normalize();
    // Fit actual pitch corners in both axes, including portrait viewports.
    const right = new THREE.Vector3().crossVectors(UP, direction).normalize();
    const up = new THREE.Vector3().crossVectors(direction, right).normalize();
    const tanV = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
    const tanH = tanV * this.camera.aspect;
    let distance = 0;
    for (const x of [-this.length / 2 - 5, this.length / 2 + 5]) {
      for (const z of [-this.pitchWidth / 2 - 4, this.pitchWidth / 2 + 4]) {
        const corner = new THREE.Vector3(x, 0, z);
        distance = Math.max(distance, corner.dot(direction) + Math.abs(corner.dot(right)) / tanH,
          corner.dot(direction) + Math.abs(corner.dot(up)) / tanV);
      }
    }
    this.camera.position.copy(direction.multiplyScalar(distance * 1.08));
    this.fitted = true;
    this.needsFit = false;
    this.followTarget = null;
    if (this.cameraMode === 'follow' && this.selected) this.follow();
    this.controls.update();
    if (this.view === 'pov') this.updatePOV();
    this.render();
  }

  /** Moves the orbit target to the selected player and shifts the camera with them (first offset 9 m up, 15 m +z). */
  follow() {
    const target = new THREE.Vector3(this.selected.x, 0, -this.selected.y);
    if (!this.followTarget) this.camera.position.copy(target).add(new THREE.Vector3(0, 9, 15));
    else this.camera.position.add(target.clone().sub(this.followTarget));
    this.followTarget = target.clone();
    this.controls.target.copy(target);
    this.controls.update();
  }

  /**
   * Places a 1.65 m eye-height camera on the selected player looking along a resolved, unambiguous facing_deg;
   * otherwise sets an unavailable status and keeps an overview camera rather than inventing a heading.
   */
  updatePOV() {
    const facing = this.currentSnapshot()?.facing;
    const resolved = facing?.is_ambiguous === false && finite(facing.facing_deg)
      && finite(facing.orientation_confidence) && Boolean(facing.resolution_method);
    if (!this.selected || !resolved) {
      this.povStatus = !this.selected ? 'Select a tracked player for POV' : 'POV unavailable: facing unresolved';
      // Keep a useful overview, never imply an arbitrary heading is body facing.
      if (this.wasPOV) { this.wasPOV = false; this.view = '3d'; this.resetCamera(); this.view = 'pov'; }
      return;
    }
    this.wasPOV = true;
    this.camera.fov = 75;
    this.camera.updateProjectionMatrix();
    const a = facing.facing_deg * Math.PI / 180;
    this.camera.position.set(this.selected.x, 1.65, -this.selected.y);
    this.camera.lookAt(this.selected.x + Math.cos(a) * 20, 1.3, -this.selected.y - Math.sin(a) * 20);
    const method = facing.resolution_method.replaceAll('_', ' ');
    this.povStatus = `Facing ${Math.round(facing.orientation_confidence)}% - ${method}`;
  }

  /** Syncs renderer size to the canvas CSS box (DPR capped at 2), refits the 3D camera unless free, and redraws. */
  resize() {
    if (this.disposed) return;
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) return;
    const width = Math.round(rect.width), height = Math.round(rect.height);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (this.width === width && this.height === height && this.dpr === dpr) return;
    this.width = width; this.height = height; this.dpr = dpr;
    this.renderer?.setPixelRatio(dpr);
    this.renderer?.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    if (this.active && this.view === '3d' && this.cameraMode !== 'free') this.resetCamera(this.cameraMode);
    this.render();
  }

  /** Projects a world position to CSS-pixel canvas coordinates, or null when outside the view frustum. */
  project(position) {
    const point = position.clone().project(this.camera);
    if (point.z < -1 || point.z > 1 || Math.abs(point.x) > 1 || Math.abs(point.y) > 1) return null;
    return { x: (point.x + 1) * this.width / 2, y: (1 - point.y) * this.height / 2 };
  }

  /**
   * Draws the WebGL frame onto the 2D canvas with non-overlapping player labels and a pose coverage/confidence status
   * bar (or the POV status). Returns false if inactive or disposed, or if the renderer is unavailable or fails.
   */
  render() {
    if (!this.active || this.disposed || this.contextLost || !this.renderer || !this.ctx || !this.width) return false;
    const { ctx: c, width: w, height: h, dpr } = this;
    try { this.renderer.render(this.scene, this.camera); }
    catch (error) { this.failure = error; this.canvas.dataset.matchRenderer = 'unavailable'; return false; }
    if (this.canvas.width !== Math.round(w * dpr)) this.canvas.width = Math.round(w * dpr);
    if (this.canvas.height !== Math.round(h * dpr)) this.canvas.height = Math.round(h * dpr);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.drawImage(this.renderer.domElement, 0, 0, w, h);
    this.canvas.dataset.matchRenderer = 'three';
    // Bodies blended between two measured samples are not called measured (AGENTS.md section 2.7).
    const blended = this.interpolatedCount;
    this.canvas.setAttribute('aria-label', this.view === 'pov' ? this.povStatus || 'Player POV'
      : `Interactive 3D match pitch. ${this.poseCount - blended} bodies from measured pose`
        + (blended ? `, ${blended} blended between measured samples` : '')
        + `, ${this.trackedCount - this.poseCount} tracking-only players.`);
    this.lastScreenPlayers = [];
    const occupied = [];
    const visible = [...this.players.values()].filter(p => p.group.visible)
      .sort((a, b) => Number(b.id === this.selectedId) - Number(a.id === this.selectedId));
    c.font = '600 11px Segoe UI, system-ui, sans-serif';
    c.textBaseline = 'middle';
    for (const p of visible) {
      if (this.view === 'pov' && this.wasPOV && p.id === this.selectedId) continue;
      const screen = this.project(p.body.group.visible ? p.body.center
        : p.group.position.clone().add(new THREE.Vector3(0, .1, 0)));
      if (!screen) continue;
      this.lastScreenPlayers.push({ playerId: p.id, ...screen });
      const labelAnchor = p.body.group.visible ? this.project(p.body.labelPosition) || screen : screen;
      let label = p.id === this.selectedId ? playerName(p.info) || String(p.id)
        : String(p.info?.jersey_number ?? p.info?.number ?? p.info?.shirt_number ?? p.id);
      if (this.layer === 'speed') label += finite(p.point.speed_mps) ? ` ${(p.point.speed_mps * 3.6).toFixed(0)} km/h` : ' --';
      if (p.poseStatus === 'missing') label += ' NO POSE';
      else if (!p.detected && this.layer === 'detection') label += ' XY EXT';
      if (this.layer === 'possession' && p.carrier) label += ' BALL';
      const tw = Math.min(c.measureText(label).width, w - 30);
      const x = Math.max(5, Math.min(w - tw - 15, labelAnchor.x - tw / 2 - 5));
      const y = Math.max(w < 520 ? 54 : 35, Math.min(h - 25, labelAnchor.y - 22));
      const box = { x, y, w: tw + 10, h: 19 };
      if (
        p.id !== this.selectedId &&
          occupied.some(b => x < b.x + b.w && x + box.w > b.x && y < b.y + b.h && y + box.h > b.y)
      ) continue;
      occupied.push(box);
      c.fillStyle = p.id === this.selectedId ? '#103c46' : 'rgba(12,25,22,.88)';
      c.fillRect(x, y, box.w, box.h);
      c.fillStyle = p.id === this.selectedId ? '#adf0ff' : '#ffffff';
      c.fillText(label, x + 5, y + 9.5, tw);
    }
    const coverage = `Bodies ${this.poseCount}/${this.trackedCount} | ${this.trackedCount - this.poseCount} no pose`;
    const quality = this.lowConfidenceCount || this.unknownConfidenceCount
      ? ` | ${this.lowConfidenceCount} low / ${this.unknownConfidenceCount} unknown confidence` : '';
    const status = this.view === 'pov' ? this.povStatus : coverage + quality
      + (this.interpolatedCount ? ' | between measured samples' : ' | measured samples');
    if (status) {
      c.fillStyle = 'rgba(12,25,22,.92)';
      c.fillRect(0, 0, w, w < 520 && this.view !== 'pov' ? 46 : 27);
      c.fillStyle = '#e8f5ef';
      if (w < 520 && this.view !== 'pov') {
        c.fillText(coverage, 10, 13, w - 20);
        c.fillText(`${this.lowConfidenceCount} low / ${this.unknownConfidenceCount} unknown confidence`
          + (this.interpolatedCount ? ' | blended' : ''), 10, 32, w - 20);
      } else c.fillText(status, 10, 14, w - 20);
    }
    return true;
  }

  /** Selects the nearest labelled player within 22 px of a primary-button click that did not drag, via onSelect. */
  pick(event) {
    const start = this.pointerStart;
    this.pointerStart = null;
    if (!this.active || !start || start.id !== event.pointerId || start.moved || event.button !== 0) return;
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > 5) return;
    const rect = this.canvas.getBoundingClientRect();
    let best = null, distance = 22;
    for (const player of this.lastScreenPlayers) {
      const d = Math.hypot(player.x - (event.clientX - rect.left), player.y - (event.clientY - rect.top));
      if (d < distance) { best = player.playerId; distance = d; }
    }
    if (best != null) this.onSelect?.(best);
  }

  /** Keyboard orbit in 3D view: arrows rotate, + / = and - zoom within limits, Home resets; switches to free mode. */
  onKey(event) {
    if (!this.active || this.view !== '3d' || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === 'Home') { event.preventDefault(); this.resetCamera(); return; }
    const spherical = new THREE.Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
    switch (event.key) {
      case 'ArrowLeft': spherical.theta -= .1; break;
      case 'ArrowRight': spherical.theta += .1; break;
      case 'ArrowUp': spherical.phi -= .1; break;
      case 'ArrowDown': spherical.phi += .1; break;
      case '+': case '=': spherical.radius *= .9; break;
      case '-': spherical.radius *= 1.1; break;
      default: return;
    }
    event.preventDefault();
    this.cameraMode = 'free';
    spherical.phi = Math.max(.01, Math.min(this.controls.maxPolarAngle, spherical.phi));
    spherical.radius = Math.max(this.controls.minDistance, Math.min(this.controls.maxDistance, spherical.radius));
    this.camera.position.copy(this.controls.target).add(new THREE.Vector3().setFromSpherical(spherical));
    this.controls.update();
  }

  /** Releases listeners, controls, registered geometry/materials and the WebGL context; restores canvas attributes. */
  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.active = false;
    this.abort.abort();
    this.resizeObserver.disconnect();
    this.controls?.dispose();
    this.geometries.forEach(value => value.dispose());
    this.materials.forEach(value => value.dispose());
    this.renderer?.dispose();
    this.renderer?.forceContextLoss();
    this.scene.clear();
    this.players.clear();
    this.lastScreenPlayers = [];
    this.canvas.style.touchAction = this.originalTouchAction;
    for (const [name, value] of [['tabindex', this.originalTabIndex], ['aria-label', this.originalAriaLabel]]) {
      if (value == null) this.canvas.removeAttribute(name); else this.canvas.setAttribute(name, value);
    }
    delete this.canvas.dataset.matchRenderer;
  }
}
