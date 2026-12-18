import * as THREE from './vendor/three.module.min.js';
import { OrbitControls } from './vendor/OrbitControls.js';

// Source XYZ is pitch X/Y plus height Z. Rotation to Three.js is (X, Z, -Y).
// Thickness is display geometry only. Optional short display blends are supplied
// by PoseBuffer; this viewer does not invent or fill missing joints.
const LINKS = [
  ['neck', 'lShoulder', .055], ['neck', 'rShoulder', .055],
  ['lShoulder', 'lElbow', .052], ['lElbow', 'lWrist', .038],
  ['rShoulder', 'rElbow', .052], ['rElbow', 'rWrist', .038],
  ['neck', 'midHip', .035], ['midHip', 'lHip', .06], ['midHip', 'rHip', .06],
  ['lHip', 'lKnee', .075], ['lKnee', 'lAnkle', .052],
  ['rHip', 'rKnee', .075], ['rKnee', 'rAnkle', .052],
  ['lAnkle', 'lHeel', .032], ['rAnkle', 'rHeel', .032],
  ['lHeel', 'lBigToe', .039], ['rHeel', 'rBigToe', .039],
  ['lBigToe', 'lSmallToe', .023], ['rBigToe', 'rSmallToe', .023],
  ['neck', 'nose', .043],
];
const JOINT_NAMES = new Set(LINKS.flatMap(([a, b]) => [a, b]));
const UP = new THREE.Vector3(0, 1, 0);
const PRESETS = {
  front: [0, 0, 1], side: [1, 0, 0], top: [0, 1, .0001], '3d': [1.25, .55, 1.8],
};
const COLORS = { left: 0x52cbbb, right: 0xf3ad6b, center: 0xc6d8e2 };
/** True when value is a finite number (rejects null, NaN and infinities). */
const finite = value => typeof value === 'number' && Number.isFinite(value);
/** True when point is an array whose first three entries (x, y, z) are finite numbers. */
const validPoint = point => Array.isArray(point) && point.length >= 3 && point.slice(0, 3).every(finite);

/** Accept the legacy joint map or {joints, pose_confidence, avg_error_cm}.
 * Confidence is the existing pipeline value, never guessed from joint coverage.
 */
export function normalizePose(input) {
  const joints = input?.joints ?? input?.skeleton ?? input;
  const entries = Object.entries(joints || {}).filter(([name, p]) => JOINT_NAMES.has(name) && validPoint(p));
  const root = validPoint(joints?.midHip) ? joints.midHip : null;
  const hips = validPoint(joints?.lHip) && validPoint(joints?.rHip)
    ? joints.lHip.map((v, i) => (v + joints.rHip[i]) / 2) : null;
  const origin = root || hips || (entries.length ? [
    entries.reduce((v, [, p]) => v + p[0], 0) / entries.length,
    entries.reduce((v, [, p]) => v + p[1], 0) / entries.length,
  ] : [0, 0]);
  const points = Object.fromEntries(entries.map(([name, p]) => [name,
    new THREE.Vector3(p[0] - origin[0], p[2], -(p[1] - origin[1])),
  ]));
  const rawConfidence = input?.pose_confidence ?? input?.pose?.pose_confidence;
  const rawError = input?.avg_error_cm ?? input?.pose?.avg_error_cm ?? input?.p90_mae_cm;
  return {
    points,
    highlighted: new Set(input?.highlightedJoints || []),
    useProjection: Boolean(input?.fallbackProjection),
    confidence: finite(rawConfidence) && rawConfidence >= 0 && rawConfidence <= 100 ? rawConfidence : null,
    errorCm: finite(rawError) && rawError >= 0 ? rawError : null,
    errorLabel: input?.p90_mae_cm != null && input?.avg_error_cm == null && input?.pose?.avg_error_cm == null
      ? 'p90 error' : 'Mean p90 error',
  };
}

/** Side colour for a joint name: teal if it starts with 'l', amber if 'r', otherwise the neutral centre colour. */
function colorFor(name) {
  return name.startsWith('l') ? COLORS.left : name.startsWith('r') ? COLORS.right : COLORS.center;
}

/** Single-player 3D skeleton viewer: offscreen Three.js render composed with status text onto the given 2D canvas. */
export class PoseViewer {
  /**
   * Sets up the scene, lights, grid, bone and joint meshes and torso box, an offscreen WebGL renderer with orbit
   * controls (recording any failure), keyboard and double-click handlers, and a ResizeObserver on the canvas.
   */
  constructor(canvas, mini = false) {
    this.canvas = canvas;
    this.mini = mini;
    this.ctx = canvas.getContext('2d');
    this.pose = normalizePose(null);
    this.view = null;
    this.disposed = false;
    this.needsFit = true;
    this.center = new THREE.Vector3(0, .95, 0);
    this.radius = 1.1;
    this.abort = new AbortController();
    this.originalTouchAction = canvas.style.touchAction;
    this.originalTabIndex = canvas.getAttribute('tabindex');
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x101b20);
    this.camera = new THREE.PerspectiveCamera(36, 1, .01, 200);
    this.camera.position.set(2.5, 1.8, 3.6);
    this.scene.add(new THREE.HemisphereLight(0xf4fbff, 0x414d49, 2.4));
    const key = new THREE.DirectionalLight(0xffffff, 2.4);
    key.position.set(-3, 6, 5);
    this.scene.add(key);
    const fill = new THREE.DirectionalLight(0xb8d9f3, 1.3);
    fill.position.set(3, 2, -4);
    this.scene.add(fill);

    this.body = new THREE.Group();
    this.scene.add(this.body);
    this.grid = new THREE.GridHelper(4, 8, 0x476569, 0x283b42);
    this.grid.material.transparent = true;
    this.grid.material.opacity = .55;
    this.scene.add(this.grid);
    this.geometry = {
      bone: new THREE.CylinderGeometry(.78, 1, 1, 16),
      joint: new THREE.SphereGeometry(1, 16, 12),
      torso: new THREE.BufferGeometry(),
    };
    this.materials = new Map();
    this.bones = LINKS.map(([a, b, radius]) => {
      const mesh = new THREE.Mesh(this.geometry.bone, this.material(colorFor(a === 'neck' || a === 'midHip' ? b : a)));
      mesh.visible = false;
      this.body.add(mesh);
      return { a, b, radius, mesh };
    });
    this.joints = new Map([...JOINT_NAMES].map(name => {
      const mesh = new THREE.Mesh(this.geometry.joint, this.material(colorFor(name)));
      mesh.visible = false;
      this.body.add(mesh);
      return [name, mesh];
    }));
    this.geometry.torso.setAttribute('position', new THREE.BufferAttribute(new Float32Array(24), 3));
    this.geometry.torso.setIndex([
      0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6,
      0, 4, 5, 0, 5, 1, 3, 2, 6, 3, 6, 7,
      0, 3, 7, 0, 7, 4, 1, 5, 6, 1, 6, 2,
    ]);
    this.torso = new THREE.Mesh(this.geometry.torso, this.material(0x647e8c));
    this.torso.material.side = THREE.DoubleSide;
    this.torso.visible = false;
    this.body.add(this.torso);
    try {
      // Render offscreen, then compose with readable status labels on the original
      // 2D canvas. This also preserves its identity and existing event handlers.
      this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.domElement.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        this.contextLost = true;
        this.render();
      }, { signal: this.abort.signal });
      this.renderer.domElement.addEventListener('webglcontextrestored', () => {
        this.contextLost = false;
        this.render();
      }, { signal: this.abort.signal });
      this.controls = new OrbitControls(this.camera, canvas);
      this.controls.enablePan = false;
      this.controls.minDistance = 1;
      this.controls.maxDistance = 12;
      this.controls.maxPolarAngle = Math.PI * .94;
      this.controls.rotateSpeed = .7;
      this.controls.zoomSpeed = .8;
      this.controls.target.copy(this.center);
      this.controls.addEventListener('change', () => this.render());
    } catch (error) {
      this.failure = error;
    }
    canvas.tabIndex = canvas.tabIndex < 0 ? 0 : canvas.tabIndex;
    canvas.setAttribute('role', 'img');
    canvas.addEventListener('keydown', event => this.onKey(event), { signal: this.abort.signal });
    canvas.addEventListener('dblclick', () => this.setView(this.view || '3d'), { signal: this.abort.signal });
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    this.resize();
  }

  /** Returns the cached MeshStandardMaterial for this colour, creating it on first use. */
  material(color) {
    if (!this.materials.has(color)) this.materials.set(color,
      new THREE.MeshStandardMaterial({ color, roughness: .55, metalness: .08 }));
    return this.materials.get(color);
  }

  /** Syncs canvas and renderer size to the CSS box (DPR capped at 2), refits the camera and redraws if changed. */
  resize() {
    if (this.disposed) return;
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) return;
    const width = Math.round(rect.width), height = Math.round(rect.height);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (this.width === width && this.height === height && this.dpr === dpr) return;
    this.width = width;
    this.height = height;
    this.dpr = dpr;
    this.canvas.width = Math.round(width * dpr);
    this.canvas.height = Math.round(height * dpr);
    this.renderer?.setPixelRatio(dpr);
    this.renderer?.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    if (this.view) this.fitCamera(false);
    this.render();
  }

  /**
   * Shows the given pose: places bones, joints and torso for valid joints only, moves the orbit target with the
   * body bounds without resetting the user's orbit, applies the view preset on change or first pose, and redraws.
   */
  update(input, view = 'front') {
    this.pose = normalizePose(input);
    const { points, highlighted } = this.pose;
    const count = Object.keys(points).length;
    this.body.visible = count > 0;
    this.grid.visible = count > 0;
    for (const { a, b, radius, mesh } of this.bones) {
      const start = points[a], end = points[b];
      const length = start && end ? start.distanceTo(end) : 0;
      mesh.visible = length > .0001;
      if (!mesh.visible) continue;
      mesh.position.copy(start).add(end).multiplyScalar(.5);
      mesh.quaternion.setFromUnitVectors(UP, end.clone().sub(start).normalize());
      const selectedRadius = highlighted.has(a) && highlighted.has(b) ? radius * 1.65 : radius;
      mesh.scale.set(selectedRadius, length, selectedRadius);
    }
    for (const [name, mesh] of this.joints) {
      mesh.visible = Boolean(points[name]);
      if (!mesh.visible) continue;
      mesh.position.copy(points[name]);
      const radius = highlighted.has(name) ? .10 : name === 'nose' ? .092 : /Hip|Knee|Shoulder/.test(name) ? .056 : .037;
      mesh.material.color.set(highlighted.has(name) ? '#f8dfac' : colorFor(name));
      mesh.scale.set(radius, name === 'nose' ? radius * 1.22 : radius, radius);
    }
    this.updateTorso(points);
    if (count) {
      const box = new THREE.Box3().setFromPoints(Object.values(points));
      box.expandByScalar(.15);
      const previousCenter = this.center.clone();
      box.getCenter(this.center);
      // Keep the whole measured skeleton inside a predictable fit, even with
      // arms extended; no per-frame camera reset during orbit or playback.
      this.radius = Math.max(.45, box.getSize(new THREE.Vector3()).length() / 2);
      if (this.controls) {
        const shift = this.center.clone().sub(previousCenter);
        this.camera.position.add(shift);
        this.controls.target.add(shift);
      }
    }
    const normalizedView = PRESETS[view] ? view : '3d';
    const firstPose = count > 0 && this.needsFit;
    if (normalizedView !== this.view || firstPose) this.setView(normalizedView);
    if (count) this.needsFit = false;
    this.resize();
    this.render();
  }

  /** Extrudes a torso box (6.5 cm each side of its plane) from shoulders and hips; hidden unless all four exist. */
  updateTorso(points) {
    const corners = ['lShoulder', 'rShoulder', 'rHip', 'lHip'].map(name => points[name]);
    this.torso.visible = corners.every(Boolean);
    if (!this.torso.visible) return;
    const lateral = corners[1].clone().sub(corners[0]);
    const vertical = corners[0].clone().add(corners[1]).sub(corners[2]).sub(corners[3]);
    const normal = lateral.cross(vertical).normalize().multiplyScalar(.065);
    const position = this.geometry.torso.attributes.position;
    for (let i = 0; i < 8; i++) {
      const p = corners[i % 4].clone().addScaledVector(normal, i < 4 ? 1 : -1);
      position.setXYZ(i, p.x, p.y, p.z);
    }
    position.needsUpdate = true;
    this.geometry.torso.computeVertexNormals();
    this.geometry.torso.computeBoundingSphere();
  }

  /** Frames the body radius in the viewport along the view preset (if resetDirection) or the current direction. */
  fitCamera(resetDirection) {
    if (!this.controls) return;
    const vertical = THREE.MathUtils.degToRad(this.camera.fov) / 2;
    const horizontal = Math.atan(Math.tan(vertical) * this.camera.aspect);
    const distance = this.radius / Math.sin(Math.min(vertical, horizontal)) * 1.15;
    const direction = resetDirection
      ? new THREE.Vector3(...PRESETS[this.view])
      : this.camera.position.clone().sub(this.controls.target);
    this.controls.target.copy(this.center);
    this.camera.position.copy(this.center).addScaledVector(direction.normalize(), distance);
    this.controls.maxDistance = Math.max(12, distance * 3);
    this.controls.minDistance = Math.max(.3, this.radius * .6);
    this.camera.far = Math.max(200, distance * 6);
    this.camera.updateProjectionMatrix();
    this.controls.update();
  }

  /** Selects a camera preset (front, side, top or 3d; unknown values fall back to 3d), refits and redraws. */
  setView(view) {
    this.view = PRESETS[view] ? view : '3d';
    this.fitCamera(true);
    this.render();
  }

  /** Keyboard orbit: arrows rotate, + / = and - zoom, Home resets the current preset; ignores modified keys. */
  onKey(event) {
    if (!this.controls || event.altKey || event.ctrlKey || event.metaKey) return;
    const offset = this.camera.position.clone().sub(this.controls.target);
    const spherical = new THREE.Spherical().setFromVector3(offset);
    switch (event.key) {
      case 'ArrowLeft': spherical.theta -= .12; break;
      case 'ArrowRight': spherical.theta += .12; break;
      case 'ArrowUp': spherical.phi -= .12; break;
      case 'ArrowDown': spherical.phi += .12; break;
      case '+': case '=': spherical.radius *= .9; break;
      case '-': spherical.radius *= 1.1; break;
      case 'Home': event.preventDefault(); this.setView(this.view || '3d'); return;
      default: return;
    }
    event.preventDefault();
    spherical.makeSafe();
    this.camera.position.copy(this.controls.target).add(new THREE.Vector3().setFromSpherical(spherical));
    this.controls.update();
  }

  /**
   * Draws the WebGL frame onto the 2D canvas with L/R legend, completeness, confidence and error labels, or an
   * unavailable message when there are no joints or WebGL failed; also updates data attributes and aria-label.
   */
  render() {
    if (this.disposed || !this.width || !this.height || !this.ctx) return;
    const { ctx: c, width: w, height: h } = this;
    c.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    c.fillStyle = '#0a2c22';
    c.fillRect(0, 0, w, h);
    const count = Object.keys(this.pose.points).length;
    const unavailable = !this.renderer || this.failure || this.contextLost;
    const complete = ['neck', 'lShoulder', 'rShoulder', 'lHip', 'rHip',
      'lElbow', 'rElbow', 'lWrist', 'rWrist', 'lKnee', 'rKnee', 'lAnkle', 'rAnkle']
      .every(name => this.pose.points[name]);
    const projection = count && unavailable && this.pose.useProjection;
    this.canvas.dataset.poseRenderer = projection ? 'projection' : unavailable ? 'unavailable' : 'three';
    this.canvas.dataset.poseStatus = !count ? 'missing' : complete ? 'available' : 'partial';
    const confidence = this.pose.confidence;
    const confidenceText = confidence == null ? 'Confidence unavailable' : `Pose confidence ${Math.round(confidence)}%`;
    this.canvas.setAttribute('aria-label', !count ? 'Pose unavailable at this frame'
      : projection ? 'Projected measured skeleton. Left teal; right amber.'
        : unavailable ? '3D unavailable: WebGL could not render the pose'
        : `${this.view || '3d'} player pose. ${complete ? '' : 'Partial pose. '}${confidenceText}. Left teal; right amber.`);
    if (projection) { this.renderProjection(); return; }
    if (!count || unavailable) {
      this.text(!count ? 'Pose unavailable' : '3D unavailable', w / 2, h / 2 - 5, '#c0ced5', 'center');
      this.text(!count ? 'No measured joints at this frame' : 'WebGL rendering is unavailable', w / 2, h / 2 + 14, '#92a7b0', 'center');
      return;
    }
    this.renderer.render(this.scene, this.camera);
    c.drawImage(this.renderer.domElement, 0, 0, w, h);
    c.fillStyle = 'rgba(16,27,32,.93)';
    c.fillRect(0, 0, w, this.mini ? 25 : 29);
    c.fillRect(0, h - (this.mini ? 25 : 44), w, this.mini ? 25 : 44);
    this.text('L', 10, 17, '#70d5c8');
    this.text('R', 29, 17, '#f3ad6b');
    this.text(complete ? 'Measured pose' : 'Partial pose', w - 10, 17, '#aebfc8', 'right');
    const qualityColor = confidence == null ? '#aebfc8' : confidence < 50 ? '#f3ad6b' : '#70d5c8';
    this.text(this.mini ? confidence == null ? 'Confidence n/a' : `Confidence ${Math.round(confidence)}%` : confidenceText,
      10, h - (this.mini ? 9 : 27), qualityColor);
    if (!this.mini) {
      const errorText = this.pose.errorCm == null ? 'Uncertainty unavailable'
        : `${this.pose.errorLabel} ${this.pose.errorCm.toFixed(1)} cm`;
      this.text(errorText, 10, h - 10, '#aebfc8');
    }
  }

  /** Draw an orthographic projection of the measured joints when WebGL is unavailable. */
  renderProjection() {
    const {ctx, width, height} = this;
    const {points, highlighted} = this.pose;
    const side = this.view === 'side';
    /** Choose the pitch axis visible in this anatomical projection. */
    const horizontal = p => side ? -p.z : p.x;
    const all = Object.values(points);
    const x = all.map(horizontal), y = all.map(p => p.y);
    const cx = (Math.min(...x) + Math.max(...x)) / 2;
    const cy = (Math.min(...y) + Math.max(...y)) / 2;
    const scale = Math.min(width * .70 / Math.max(.22, Math.max(...x) - Math.min(...x)),
      height * .64 / Math.max(.18, Math.max(...y) - Math.min(...y)));
    /** Map a body-relative point onto the fitted canvas. */
    const project = p => [width / 2 + (horizontal(p) - cx) * scale, height / 2 - (p.y - cy) * scale];
    ctx.lineCap = 'round';
    for (const [a, b] of LINKS) {
      if (!points[a] || !points[b]) continue;
      ctx.beginPath();
      ctx.moveTo(...project(points[a]));
      ctx.lineTo(...project(points[b]));
      ctx.strokeStyle = highlighted.has(a) && highlighted.has(b) ? '#f8dfac' : '#829b9e';
      ctx.lineWidth = highlighted.has(a) && highlighted.has(b) ? 4 : 2;
      ctx.stroke();
    }
    for (const [name, point] of Object.entries(points)) {
      ctx.beginPath();
      ctx.arc(...project(point), highlighted.has(name) ? 5 : 3.2, 0, Math.PI * 2);
      ctx.fillStyle = highlighted.has(name) ? '#f8dfac' : colorFor(name);
      ctx.fill();
    }
    this.text(side ? 'SIDE PROJECTION' : 'FRONT PROJECTION', width - 10, 19, '#aebfc8', 'right');
    this.text('Measured joints · WebGL rendering is unavailable', 10, height - 12, '#aebfc8');
  }

  /** Draws one 11px label on the 2D canvas, limited to the canvas width minus 20 px. */
  text(value, x, y, color, align = 'left') {
    this.ctx.font = '11px Archivo, system-ui, sans-serif';
    this.ctx.fillStyle = color;
    this.ctx.textAlign = align;
    this.ctx.textBaseline = 'alphabetic';
    this.ctx.fillText(value, x, y, Math.max(1, this.width - 20));
  }

  /** Stops observers and listeners, restores canvas tabindex and touch-action, and frees GPU resources. */
  dispose() {
    this.disposed = true;
    this.resizeObserver.disconnect();
    this.abort.abort();
    this.controls?.dispose();
    this.canvas.style.touchAction = this.originalTouchAction;
    if (this.originalTabIndex == null) this.canvas.removeAttribute('tabindex');
    else this.canvas.setAttribute('tabindex', this.originalTabIndex);
    Object.values(this.geometry).forEach(geometry => geometry.dispose());
    this.materials.forEach(material => material.dispose());
    this.grid.geometry.dispose();
    this.grid.material.dispose();
    this.renderer?.dispose();
    this.renderer?.forceContextLoss();
  }
}
