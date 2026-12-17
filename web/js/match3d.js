import * as THREE from './vendor/three.module.min.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { playerName } from './identity.js';
import { MeasuredBody } from './measured-body.js';
import { MatchKit } from './match-kit.js';
import { ballMap, buildStadium, releaseStadium, shadowMap } from './stadium.js';
import { StadiumVR } from './stadium-vr.js';

/** True when value is a finite number (rejects null, NaN and infinities). */
const finite = value => typeof value === 'number' && Number.isFinite(value);
/** True when point has finite x and y pitch coordinates. */
const xy = point => finite(point?.x) && finite(point?.y);
// The same yellow and red cards as --elevated and --risk in tokens.css.
const LOAD_COLOUR = { elevated: '#ffd23f', high: '#ff5a47' };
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
    this.backdrop = new THREE.Color('#07261c');
    this.scene.background = this.backdrop;
    this.groundHeight = 0;
    this.quality = 1;
    this.vr = new StadiumVR(this);
    this.camera = new THREE.PerspectiveCamera(42, 1, .1, 1600);
    this.scene.add(new THREE.HemisphereLight(0xf2fff9, 0x445044, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 2.5);
    sun.position.set(-35, 80, 45);
    this.scene.add(sun);
    this.shadowGeometry = this.geometry(new THREE.PlaneGeometry(1.7, 1));
    this.shadowMaterial = this.material(new THREE.MeshBasicMaterial({
      map: shadowMap(), transparent: true, depthWrite: false,
    }));
    this.markerGeometry = this.geometry(new THREE.CylinderGeometry(.62, .9, .08, 16));
    this.ringGeometry = this.geometry(new THREE.RingGeometry(1.15, 1.35, 40));
    this.ball = new THREE.Mesh(this.geometry(new THREE.SphereGeometry(.2, 24, 16)),
      this.material(new THREE.MeshStandardMaterial({ map: ballMap(), roughness: .65 })));
    this.ball.visible = false;
    this.scene.add(this.ball);
    this.ballShadow = new THREE.Mesh(this.geometry(new THREE.CircleGeometry(.5, 24)),
      this.material(new THREE.MeshBasicMaterial({ color: '#091711', transparent: true, opacity: .55 })));
    this.ballShadow.rotation.x = -Math.PI / 2;
    this.ballShadow.visible = false;
    this.scene.add(this.ballShadow);
    this.length = 105;
    this.pitchWidth = 68;
    try {
      this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.domElement.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        this.contextLost = true;
        void this.exitVR();
        this.canvas.dataset.matchRenderer = 'unavailable';
      }, { signal: this.abort.signal });
      this.renderer.domElement.addEventListener('webglcontextrestored', () => {
        this.contextLost = false;
        this.render();
      }, { signal: this.abort.signal });
      // In the page, the wheel scrolls. Ctrl, Cmd, a trackpad pinch or full screen zooms the pitch instead.
      canvas.addEventListener('wheel', event => {
        this.controls.enableZoom = !this.immersive || event.ctrlKey || event.metaKey
          || Boolean(document.fullscreenElement);
      }, { capture: true, passive: true, signal: this.abort.signal });
      this.controls = new OrbitControls(this.camera, canvas);
      this.controls.enabled = false;
      this.controls.enableDamping = false;
      this.controls.minDistance = 5;
      this.controls.maxDistance = 900;
      this.controls.maxPolarAngle = Math.PI / 2 - .025;
      this.controls.screenSpacePanning = false;
      this.controls.rotateSpeed = .65;
      this.controls.zoomSpeed = .9;
      this.controls.addEventListener('change', () => {
        // A plain click selects a player. Only a real drag, pinch or wheel takes over a directed camera.
        if (this.steering && (!this.pointerStart || this.pointerStart.moved)) this.release();
        this.render();
      });
      this.controls.addEventListener('start', () => { this.steering = true; });
      this.controls.addEventListener('end', () => { this.steering = false; });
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

  /** Rebuild static scenery only when the match supplies different dimensions. */
  buildPitch(length, width) {
    releaseStadium(this.pitch);
    this.length = length;
    this.pitchWidth = width;
    this.pitch = buildStadium(length, width);
    this.scene.add(this.pitch);
    this.needsFit = true;
  }

  /** Hand the camera to the user once, letting the host update its camera controls. */
  release() {
    if (this.cameraMode === 'free') return;
    this.cameraMode = 'free';
    this.cameraStatus = '';
    this.canvas.dispatchEvent(new Event('camerafree'));
  }

  /** Open optional WebXR playback from the player's position in response to a gesture. */
  enterVR(tick) { return this.vr.enter(tick); }

  /** Close any active headset session. */
  exitVR() { return this.vr.exit(); }

  /** Create tracking and contact markers. The body style is selected when a pose is first drawn. */
  createPlayer(id) {
    const group = new THREE.Group();
    const material = this.material(new THREE.MeshStandardMaterial({ roughness: .65, transparent: true }));
    const marker = new THREE.Mesh(this.markerGeometry, material);
    marker.position.y = .045;
    const ringMaterial = this.material(new THREE.MeshBasicMaterial({ color: '#65e1ff', side: THREE.DoubleSide }));
    const ring = new THREE.Mesh(this.ringGeometry, ringMaterial);
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = .055;
    const shadow = new THREE.Mesh(this.shadowGeometry, this.shadowMaterial);
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.set(.13, .012, -.18);
    group.add(marker, ring, shadow);
    this.scene.add(group);
    const result = { id, group, marker, ring, shadow, material, ringMaterial };
    this.players.set(id, result);
    return result;
  }

  /**
   * Renders one tracking frame in the '3d' or 'pov' view: positions markers, ball and pose bodies, then fits or moves
   * the camera. Returns false without drawing for other views or when WebGL is unavailable, so the caller draws 2D.
   * Insets (CSS px per side) name the part of the canvas that panels cover, so the camera frames what stays free.
   * A positive glide (ms since the last draw) eases ball-directed cameras. Zero places them exactly.
   */
  update({ meta, frame, selectedId, snapshot, view = '3d', layer = 'tracking',
    immersive = false, camera, labels = true, glide = 0, approach = 1, fromLibrary = false,
    loads = null, insets = null } = {}) {
    if (this.disposed) return false;
    const previousView = this.view;
    this.view = view;
    this.active = (view === '3d' || view === 'pov') && Boolean(this.renderer && !this.failure && !this.contextLost && this.ctx);
    if (this.controls) this.controls.enabled = this.active && view === '3d' && approach >= 1;
    const pageScroll = immersive && !document.fullscreenElement;
    this.canvas.style.touchAction = this.active ? pageScroll ? 'pan-y' : 'none' : this.originalTouchAction;
    if (!this.active) { this.lastScreenPlayers = []; void this.exitVR(); return false; }
    this.immersive = immersive;
    this.labels = labels && approach >= 1;
    this.loads = loads;
    this.updating = true;
    // The page paints the sky behind an immersive stadium.
    this.scene.background = immersive && !this.vr.active ? null : this.backdrop;
    this.settle();
    this.canvas.tabIndex = approach >= 1 ? 0 : -1;
    this.frame = frame;
    this.selectedId = selectedId == null ? null : Number(selectedId);
    this.snapshot = snapshot;
    this.layer = layer;
    if (meta !== this.meta || !this.pitch) {
      this.meta = meta;
      this.playerMap = new Map((meta?.players || []).map(p => [Number(p.player_id), p]));
      this.teamMap = new Map((meta?.teams || []).map(t => [Number(t.team_id), t]));
      const length = finite(meta?.pitch_length) && meta.pitch_length > 40 ? meta.pitch_length : 105;
      const width = finite(meta?.pitch_width) && meta.pitch_width > 30 ? meta.pitch_width : 68;
      if (!this.pitch || length !== this.length || width !== this.pitchWidth) this.buildPitch(length, width);
    }
    this.selected = (frame?.players || []).find(p => Number(p.player_id) === this.selectedId && xy(p));
    for (const player of this.players.values()) { player.group.visible = false; player.body.group.visible = false; }
    for (const point of frame?.players || []) {
      if (!xy(point) || point.player_id == null) continue;
      const id = Number(point.player_id);
      const player = this.players.get(id) || this.createPlayer(id);
      const style = immersive ? 'kit' : 'skeleton';
      if (!player[style]) {
        player[style] = immersive ? new MatchKit(this) : new MeasuredBody(this);
        this.scene.add(player[style].group);
      }
      player.body = player[style];
      const info = this.playerMap.get(id);
      const team = this.teamMap.get(Number(info?.team_id));
      const detected = point.is_detected !== false && point.is_detected !== 0;
      const carrier = frame?.ball?.possession_player_id != null && Number(frame.ball.possession_player_id) === id;
      const possessionTeam = Boolean(frame?.ball?.possession_group && frame.ball.possession_group === team?.side);
      const color = layer === 'speed' ? speedColor(point.speed_mps) : layer === 'detection' && !detected ? '#8da0ad'
        : /^#[\da-f]{3}([\da-f]{3})?$/i.test(team?.jersey_color || '') ? team.jersey_color : '#69b9ef';
      player.group.visible = true;
      player.group.position.set(point.x, this.groundHeight, -point.y);
      player.marker.visible = true;
      player.material.color.set(color);
      player.color = color;
      player.material.opacity = detected ? 1 : .42;
      player.material.wireframe = !detected;
      player.load = loads?.get(id) || null;
      player.ring.visible = Boolean(player.load) || id === this.selectedId
        || (layer === 'possession' && (carrier || possessionTeam));
      player.ringMaterial.color.set(player.load ? LOAD_COLOUR[player.load.level]
        : id === this.selectedId ? '#f4f6ec' : carrier ? '#ffd23f' : '#8ae7ad');
      player.ring.scale.setScalar(player.load && this.cameraMode !== 'chase' ? 1.1
        : immersive ? .65 : id === this.selectedId ? 1.3 : 1);
      player.point = point;
      player.info = info;
      player.detected = detected;
      player.carrier = carrier;
    }
    const ball = frame?.ball;
    this.ball.visible = xy(ball) && finite(ball.z);
    this.ballShadow.visible = xy(ball);
    if (this.ball.visible) this.ball.position.set(ball.x, ball.z, -ball.y);
    if (this.ballShadow.visible) this.ballShadow.position.set(ball.x, .045 + this.groundHeight, -ball.y);
    this.updateSkeleton();
    this.resize();
    const from = glide > 0 && this.fitted && this.controls ? {
      position: this.camera.position.clone(), target: this.controls.target.clone(), fov: this.camera.fov,
    } : null;
    const reframed = this.frameFree(insets, approach);
    const request = camera !== this.requestedCamera;
    this.requestedCamera = camera;
    if (!this.fitted || this.needsFit || (previousView && previousView !== view && view === '3d') ||
      (request && camera) || (reframed && this.cameraMode === 'broadcast')) this.resetCamera(camera);
    this.cameraStatus = '';
    if (view === 'pov') this.updatePOV();
    else if (this.cameraMode === 'player' || this.cameraMode === 'chase') this.trackBall();
    else if (this.cameraMode === 'follow') {
      if (this.selected) this.follow();
      else this.overview('Player missing · overview');
    }
    if (from && view === '3d' && ['player', 'chase'].includes(this.cameraMode)) this.ease(from, glide);
    this.tracked = this.selected ? { id: this.selectedId, x: this.selected.x, y: this.selected.y } : null;
    if (approach < 1 && view === '3d' && this.controls) this.flyIn(Math.max(0, approach), fromLibrary);
    this.updating = false;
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
    this.interpolatedCount = 0; this.nearestCount = 0; this.trackedCount = 0;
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
      const number = player.info?.jersey_number ?? player.info?.number ?? player.info?.shirt_number;
      const visible = player.body.update(sample, player.color, number, player.load);
      player.shadow.visible = visible;
      player.marker.visible = !visible;
      if (!visible) { player.poseStatus = 'missing'; continue; }
      this.poseCount++;
      if (player.body.lowConfidence) this.lowConfidenceCount++;
      if (player.body.unknownConfidence) this.unknownConfidenceCount++;
      if (sample?.pose_status === 'interpolated') this.interpolatedCount++;
      if (sample?.pose_status === 'nearest') this.nearestCount++;
    }
    this.canvas.dataset.poseCount = String(this.poseCount);
    this.canvas.dataset.poseMissing = String(this.trackedCount - this.poseCount);
  }

  /** Frame the whole pitch before applying a preset, keeping its fallback valid at every aspect ratio. */
  resetCamera(mode = 'broadcast') {
    if (!this.controls || this.disposed) return;
    this.cameraMode = ['broadcast', 'top', 'follow', 'player', 'chase', 'free'].includes(mode) ? mode : 'broadcast';
    this.cameraStatus = '';
    this.fitPitch();
    if (this.cameraMode === 'follow' && this.selected) this.follow();
    if (this.cameraMode === 'player' || this.cameraMode === 'chase') this.trackBall();
    if (this.view === 'pov') this.updatePOV();
    this.render();
  }

  /** Share of the canvas, per axis, that no panel covers. */
  get free() {
    const { left = 0, right = 0, top = 0, bottom = 0 } = this.insets || {};
    return {
      w: Math.max(.2, 1 - (left + right) / (this.width || 1)),
      h: Math.max(.2, 1 - (top + bottom) / (this.height || 1)),
    };
  }

  /** Move the optical centre to the middle of the uncovered area. Returns whether that area changed. */
  frameFree(insets, approach) {
    const before = this.free;
    this.insets = insets;
    const { left = 0, right = 0, top = 0, bottom = 0 } = insets || {}, free = this.free;
    const changed = Math.abs(before.w - free.w) + Math.abs(before.h - free.h) > .001;
    const share = Math.max(0, Math.min(1, approach)) ** 3;
    const x = (right - left) / 2 * share, y = (bottom - top) / 2 * share;
    if (x || y) this.camera.setViewOffset(this.width, this.height, x, y, this.width, this.height);
    else if (this.camera.view) this.camera.clearViewOffset();
    return changed;
  }

  /** Return to the camera that the scroll approach was leading to. */
  settle() {
    if (!this.settled) return;
    this.camera.position.copy(this.settled.position);
    this.controls.target.copy(this.settled.target);
    this.camera.fov = this.settled.fov;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(this.settled.target);
    this.settled = null;
  }

  /** Place the camera between a view of the whole stadium (0) and the current perspective (1). */
  flyIn(amount, fromLibrary) {
    const { position, fov } = this.camera, { target } = this.controls;
    this.settled = { position: position.clone(), target: target.clone(), fov };
    if (fromLibrary) {
      // Start on the same side as the fitted camera, including the behind-goal view on tall screens.
      // Moving on an arc keeps the pitch centred and avoids a zoom past the final camera position.
      const orbit = new THREE.Spherical().setFromVector3(position.sub(target));
      const remaining = 1 - amount;
      orbit.radius *= 1 + .58 * remaining;
      orbit.theta -= .43 * remaining;
      orbit.phi += .19 * remaining;
      position.setFromSpherical(orbit).add(target);
      this.camera.lookAt(target);
      return;
    }
    const t = amount * amount * (3 - 2 * amount), u = 1 - t;
    // A narrow screen needs more distance to hold the same stadium.
    const reach = Math.max(1, 1.35 / this.camera.aspect);
    const outside = new THREE.Vector3(-112, 58, 168).multiplyScalar(reach);
    const above = new THREE.Vector3(-34, 92, 104);
    position.set(0, 0, 0).addScaledVector(outside, u * u).addScaledVector(above, 2 * u * t)
      .addScaledVector(this.settled.position, t * t);
    // On a phone the stadium floats above the copy instead of behind it.
    target.lerp(new THREE.Vector3(0, (this.camera.aspect < .8 ? -34 : 5) * reach, 0), u);
    this.camera.fov = 40 * u + fov * t;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(target);
  }

  /** Trade sharpness for speed on computers that draw the scene slowly. */
  easeLoad(frameMs) {
    this.slowFrames = frameMs > 45 ? (this.slowFrames || 0) + 1 : 0;
    if (this.slowFrames < 4 || this.quality <= .3) return;
    this.slowFrames = 0;
    this.quality = Math.max(.3, this.quality * .6);
    this.resize();
  }

  /** Fit all pitch corners and reset camera offsets left by other perspectives. */
  fitPitch() {
    this.camera.fov = 42;
    this.camera.updateProjectionMatrix();
    this.controls.target.set(0, 0, 0);
    // On a tall screen the camera stands behind a goal, so the length of the pitch runs down the screen.
    const tall = this.camera.aspect * this.free.w / this.free.h < .8;
    const direction = this.cameraMode === 'top' ? new THREE.Vector3(0, 1, .0001)
      : this.immersive && tall ? new THREE.Vector3(-1.15, this.lowAngle ? .62 : 1.25, .0001)
        : this.immersive ? new THREE.Vector3(0, this.lowAngle ? .62 : 1, 1.15) : new THREE.Vector3(.16, .92, 1.2);
    direction.normalize();
    // Fit actual pitch corners in both axes, including portrait viewports.
    const right = new THREE.Vector3().crossVectors(UP, direction).normalize();
    const up = new THREE.Vector3().crossVectors(direction, right).normalize();
    const tanV = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
    const tanH = tanV * this.camera.aspect * this.free.w;
    const freeV = tanV * this.free.h;
    let distance = 0;
    for (const x of [-this.length / 2 - 5, this.length / 2 + 5]) {
      for (const z of [-this.pitchWidth / 2 - 4, this.pitchWidth / 2 + 4]) {
        const corner = new THREE.Vector3(x, 0, z);
        distance = Math.max(distance, corner.dot(direction) + Math.abs(corner.dot(right)) / tanH,
          corner.dot(direction) + Math.abs(corner.dot(up)) / freeV);
      }
    }
    this.camera.position.copy(direction.multiplyScalar(distance * (this.immersive ? 1 : 1.08)));
    this.fitted = true;
    this.needsFit = false;
    this.followTarget = null;
    this.controls.update();
  }

  /** Keep the requested camera mode so it can recover on the next usable tracking sample. */
  overview(reason) {
    this.cameraStatus = reason;
    this.fitPitch();
  }

  /** A ball-directed virtual camera, independent of body facing, eye tracking or any model output. */
  trackBall() {
    const ball = this.frame?.ball;
    if (!this.selected) return this.overview('Player missing · overview');
    if (!xy(ball)) return this.overview('Ball missing · overview');
    const { x, y } = this.selected;
    const dx = ball.x - x, dz = y - ball.y;
    const distance = Math.hypot(dx, dz);
    if (distance < .001) return this.overview('Ball direction unavailable · overview');
    const ux = dx / distance, uz = dz / distance;
    const eye = this.cameraMode === 'player';
    const offset = Math.min(1.25, this.camera.aspect * .82);
    // Panels cover the lower edge of the page, so the camera stands back until the player's feet are in view.
    const back = this.insets ? 4.5 * Math.min(1.8, 1 / this.free.h + .15) : 4.5;
    this.camera.fov = eye ? 76 : this.camera.aspect < 1 ? 61 : 48;
    this.camera.updateProjectionMatrix();
    if (eye) this.camera.position.set(x, 1.65, -y);
    else this.camera.position.set(x - back * ux - offset * uz, 2.2 * back / 4.5, -y - back * uz + offset * ux);
    // Player height turns straight to the ball. The chase view looks past the player towards it.
    const aim = eye ? distance : Math.max(4, Math.min(distance, 9));
    const tx = x + aim * ux, tz = -y + aim * uz;
    const { position } = this.camera;
    const reach = Math.max(1, Math.hypot(tx - position.x, tz - position.z));
    const flight = Math.max(1, Math.hypot(ball.x - position.x, -ball.y - position.z));
    const elevation = THREE.MathUtils.radToDeg(Math.atan2((finite(ball.z) ? ball.z : 0) - position.y, flight));
    let tilt = this.tilt(elevation, eye ? [-14, 5] : [-9, 2]);
    if (!eye && this.insets) {
      // Keep the player's feet above whatever covers the lower edge.
      const feet = THREE.MathUtils.radToDeg(Math.atan2(-position.y, back));
      tilt = Math.min(tilt, feet + this.camera.fov / 2 * .86 * this.free.h);
    }
    this.controls.target.set(tx, position.y + reach * Math.tan(THREE.MathUtils.degToRad(tilt)), tz);
    this.camera.lookAt(this.controls.target);
  }

  /** Keep the horizon in view and tilt further only as needed to hold the ball inside the frame. */
  tilt(elevation, [low, high]) {
    const margin = this.camera.fov * .36;
    const level = THREE.MathUtils.clamp(elevation, low, high);
    return THREE.MathUtils.clamp(level, elevation - margin, elevation + margin);
  }

  /**
   * Approach the exact camera exponentially, carrying the selected player's own displacement so running adds no lag.
   * Player height keeps its position on the player. Only the viewing direction is smoothed.
   */
  ease(from, elapsed) {
    const amount = 1 - Math.exp(-elapsed / 420);
    const { position } = this.camera, { target } = this.controls;
    if (this.selected && this.tracked?.id === this.selectedId) {
      const moved = new THREE.Vector3(this.selected.x - this.tracked.x, 0, this.tracked.y - this.selected.y);
      if (moved.length() < 3) { from.position.add(moved); from.target.add(moved); }
    }
    if (this.cameraMode !== 'player' || this.cameraStatus) position.lerpVectors(from.position, position.clone(), amount);
    target.lerpVectors(from.target, target.clone(), amount);
    this.camera.fov = from.fov + (this.camera.fov - from.fov) * amount;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(target);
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
    if (this.disposed || this.vr.active) return;
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) return;
    const width = Math.round(rect.width), height = Math.round(rect.height);
    const dpr = Math.min(window.devicePixelRatio || 1, this.immersive ? 1.5 : 2) * this.quality;
    if (this.width === width && this.height === height && this.dpr === dpr) return;
    this.width = width; this.height = height; this.dpr = dpr;
    this.renderer?.setPixelRatio(dpr);
    this.renderer?.setSize(width, height, false);
    this.settle();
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

  /** Render the selected perspective without passing the camera through the selected athlete's geometry. */
  drawScene(camera, inside) {
    const player = inside && this.players.get(this.selectedId);
    const groupVisible = player?.group?.visible, bodyVisible = player?.body?.group.visible;
    if (player) player.group.visible = player.body.group.visible = false;
    const close = this.immersive && !this.cameraStatus && ['player', 'chase'].includes(this.cameraMode);
    // A real ball is 0.22 m across: true size up close, a little larger from the wide cameras so it can be seen.
    this.ball.scale.setScalar(inside || close ? .55 : 1);
    this.ballShadow.scale.setScalar((inside || close) && this.ball.visible ? .46 : 1);
    this.ballShadow.material.color.set(this.ball.visible ? '#091711' : '#f5ffff');
    this.ballShadow.material.opacity = this.ball.visible ? .46 : .95;
    try { this.renderer.render(this.scene, camera); }
    finally {
      if (player) {
        player.group.visible = groupVisible;
        player.body.group.visible = bodyVisible;
      }
    }
  }

  /**
   * Draws the WebGL frame onto the 2D canvas with non-overlapping player labels and a pose coverage/confidence status
   * bar (or the POV status). Returns false if inactive or disposed, or if the renderer is unavailable or fails.
   */
  render() {
    if (!this.active || this.disposed || this.contextLost || !this.renderer || !this.ctx || !this.width) return false;
    if (this.updating || this.vr.active) return true;
    const { ctx: c, width: w, height: h, dpr } = this;
    const inside = this.view === 'pov' ? this.wasPOV : this.cameraMode === 'player' && !this.cameraStatus;
    try { this.drawScene(this.camera, inside); }
    catch (error) { this.failure = error; this.canvas.dataset.matchRenderer = 'unavailable'; return false; }
    if (this.canvas.width !== Math.round(w * dpr)) this.canvas.width = Math.round(w * dpr);
    if (this.canvas.height !== Math.round(h * dpr)) this.canvas.height = Math.round(h * dpr);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, h);
    c.drawImage(this.renderer.domElement, 0, 0, w, h);
    this.canvas.dataset.matchRenderer = 'three';
    this.canvas.dataset.cameraMode = this.cameraStatus ? 'broadcast' : this.cameraMode;
    // Bodies blended between two measured samples are not called measured (AGENTS.md section 2.7).
    const blended = this.interpolatedCount;
    const cameraLabel = this.cameraStatus || (this.immersive ? `${this.cameraMode} camera` : '');
    this.canvas.setAttribute('aria-label', this.view === 'pov' ? this.povStatus || 'Player POV'
      : `Interactive 3D match pitch. ${cameraLabel} ${this.poseCount - blended - this.nearestCount} bodies from measured pose`
        + (this.nearestCount ? `, ${this.nearestCount} nearest samples` : '')
        + (blended ? `, ${blended} blended between measured samples` : '')
        + `, ${this.trackedCount - this.poseCount} tracking-only players.`);
    this.lastScreenPlayers = [];
    const occupied = [];
    const visible = [...this.players.values()].filter(p => p.group.visible)
      .sort((a, b) => Number(b.id === this.selectedId) - Number(a.id === this.selectedId)
        || Number(Boolean(b.load)) - Number(Boolean(a.load)));
    c.font = '650 12px Archivo, system-ui, sans-serif';
    c.textBaseline = 'middle';
    for (const p of visible) {
      if (inside && p.id === this.selectedId) continue;
      const screen = this.project(p.body.group.visible ? p.body.center
        : p.group.position.clone().add(new THREE.Vector3(0, .1, 0)));
      if (!screen) continue;
      this.lastScreenPlayers.push({ playerId: p.id, ...screen });
      if (!this.labels && !p.load) continue;
      const labelAnchor = p.body.group.visible ? this.project(p.body.labelPosition) || screen : screen;
      let label = p.id === this.selectedId ? playerName(p.info) || String(p.id)
        : String(p.info?.jersey_number ?? p.info?.number ?? p.info?.shirt_number ?? p.id);
      if (this.layer === 'speed') label += finite(p.point.speed_mps) ? ` ${(p.point.speed_mps * 3.6).toFixed(0)} km/h` : ' --';
      if (p.poseStatus === 'missing') label += ', no pose';
      else if (!p.detected && this.layer === 'detection') label += ', estimated';
      else if (this.immersive && p.body.lowConfidence) label += ', low confidence';
      else if (this.immersive && p.body.unknownConfidence) label += ' ?';
      if (this.layer === 'possession' && p.carrier) label += ', on the ball';
      if (p.load) label = `${playerName(p.info) || p.id}: ${p.load.label}`;
      const tw = Math.min(c.measureText(label).width, w - 30);
      const x = Math.max(5, Math.min(w - tw - 15, labelAnchor.x - tw / 2 - 5));
      const top = this.immersive ? 7 : w < 520 ? 54 : 35;
      const y = Math.max(top, Math.min(h - 25, labelAnchor.y - 22));
      const box = { x, y, w: tw + 10, h: 19 };
      if (
        p.id !== this.selectedId &&
          occupied.some(b => x < b.x + b.w && x + box.w > b.x && y < b.y + b.h && y + box.h > b.y)
      ) continue;
      occupied.push(box);
      c.fillStyle = p.load ? LOAD_COLOUR[p.load.level] : p.id === this.selectedId ? '#f4f6ec' : 'rgba(4,24,18,.82)';
      c.beginPath();
      c.roundRect(x, y, box.w, box.h, 6);
      c.fill();
      c.fillStyle = p.load || p.id === this.selectedId ? '#062019' : '#f4f6ec';
      c.fillText(label, x + 5, y + 9.5, tw);
    }
    // Models drawn into the match (model-marks.js) label themselves over the image.
    this.overlay?.(c, position => this.project(position), occupied);
    if (this.immersive) return true;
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
    this.release();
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
    void this.exitVR();
    this.abort.abort();
    this.resizeObserver.disconnect();
    this.controls?.dispose();
    releaseStadium(this.pitch);
    this.shadowMaterial.map.dispose();
    this.ball.material.map.dispose();
    for (const player of this.players.values()) {
      player.kit?.dispose();
      player.skeleton?.bones.dispose();
      player.skeleton?.joints.dispose();
    }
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
    delete this.canvas.dataset.cameraMode;
  }
}
