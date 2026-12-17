import * as THREE from './vendor/three.module.min.js';
import { paint } from './stadium.js';

const UP = new THREE.Vector3(0, 1, 0);
const GRAPHITE = new THREE.Color('#5b6d77');
const TRIM = new THREE.Color('#eef8fb');
const BOOTS = new THREE.Color('#f4f6ec');
// Above 1 so a marked limb stays vivid on its shaded side.
const LOAD = {
  elevated: new THREE.Color('#ffd23f').multiplyScalar(1.35),
  high: new THREE.Color('#ff3b2f').multiplyScalar(1.7),
};
const NAMES = ['nose', 'neck', 'midHip', ...['l', 'r'].flatMap(side =>
  ['Shoulder', 'Elbow', 'Wrist', 'Hip', 'Knee', 'Ankle', 'Heel', 'BigToe'].map(name => side + name))];

/** Repeated number on both sides avoids asserting a forward direction from the shoulder axis alone. */
function shirtMap(colour, number) {
  const [r, g, b] = colour.toArray();
  const trim = .2126 * r + .7152 * g + .0722 * b > .38 ? '#122335' : '#f5ffff';
  return paint(256, 128, c => {
    c.fillStyle = colour.getStyle();
    c.fillRect(0, 0, 256, 128);
    c.fillStyle = '#ffffff10';
    for (let x = 0; x < 256; x += 16) c.fillRect(x, 0, 8, 128);
    c.fillStyle = trim;
    c.fillRect(0, 0, 256, 4);
    c.fillRect(0, 115, 256, 2);
    if (number == null) return;
    c.font = '900 62px Archivo, system-ui, sans-serif';
    c.textAlign = 'center';
    for (const x of [64, 192]) c.fillText(String(number), x, 86, 74);
  });
}

/** Decorative silhouettes fitted to the supplied XYZ joints. No hidden animation or inferred limbs. */
export class MatchKit {
  /** One instanced surface per body for the articulated limbs and one numbered shirt. */
  constructor(owner) {
    owner.kitGeometry ??= {
      joint: owner.geometry(new THREE.SphereGeometry(1, 10, 8)),
      shirt: owner.geometry(new THREE.CylinderGeometry(1, .84, 1, 18, 1, false, Math.PI / 2)),
    };
    owner.kitMaterial ??= owner.material(new THREE.MeshLambertMaterial());
    this.group = new THREE.Group();
    this.limbs = new THREE.InstancedMesh(owner.kitGeometry.joint, owner.kitMaterial, 48);
    this.limbs.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.limbs.frustumCulled = false;
    this.material = owner.material(new THREE.MeshLambertMaterial());
    this.shirt = new THREE.Mesh(owner.kitGeometry.shirt, this.material);
    this.group.add(this.limbs, this.shirt);
    this.group.visible = false;
    this.positions = Object.fromEntries(NAMES.map(name => [name, new THREE.Vector3()]));
    this.joints = {};
    this.transform = new THREE.Object3D();
    this.delta = new THREE.Vector3();
    this.center = new THREE.Vector3();
    this.labelPosition = new THREE.Vector3();
    this.colour = new THREE.Color();
    this.shorts = new THREE.Color();
    this.chest = new THREE.Vector3();
    this.waist = new THREE.Vector3();
    this.lateral = new THREE.Vector3();
    this.normal = new THREE.Vector3();
    this.basis = new THREE.Matrix4();
  }

  /** Append a transformed piece to this body's current batch. */
  append(colour) {
    this.transform.updateMatrix();
    this.limbs.setMatrixAt(this.limbs.count, this.transform.matrix);
    this.limbs.setColorAt(this.limbs.count++, colour);
  }

  /** Fit an ellipsoid directly over a supplied joint. */
  joint(point, radius, colour, height = radius) {
    if (!point) return;
    this.transform.position.copy(point);
    this.transform.scale.set(radius, height, radius);
    this.transform.quaternion.identity();
    this.append(colour);
  }

  /** Fit a garment, limb or boot along a fraction of a valid joint-to-joint segment. */
  segment(start, end, radius, colour, from = 0, to = 1) {
    if (!start || !end) return;
    const length = this.delta.subVectors(end, start).length();
    if (length < .0001) return;
    this.transform.position.lerpVectors(start, end, (from + to) / 2);
    this.transform.quaternion.setFromUnitVectors(UP, this.delta.multiplyScalar(1 / length));
    this.transform.scale.set(radius, length * (to - from) / 2 + radius * .62, radius);
    this.append(colour);
  }

  /** Align the symmetric jersey with the measured shoulder and pelvis centres when all four joints exist. */
  torso(number) {
    const { lShoulder, rShoulder, lHip, rHip } = this.joints;
    this.shirt.visible = false;
    if (!lShoulder || !rShoulder || !lHip || !rHip) return;
    this.chest.lerpVectors(lShoulder, rShoulder, .5);
    this.waist.lerpVectors(lHip, rHip, .5);
    const height = this.delta.subVectors(this.chest, this.waist).length();
    const width = this.lateral.subVectors(lShoulder, rShoulder).length();
    if (height < .0001 || width < .0001) return;
    this.delta.normalize();
    this.normal.crossVectors(this.lateral, this.delta);
    if (this.normal.lengthSq() < 1e-8) return;
    this.normal.normalize();
    this.lateral.crossVectors(this.delta, this.normal);
    this.shirt.position.lerpVectors(this.waist, this.chest, .52);
    this.shirt.quaternion.setFromRotationMatrix(this.basis.makeBasis(this.lateral, this.delta, this.normal));
    this.shirt.scale.set(width * .53, height * 1.07, .139);
    this.shirt.visible = true;
    const key = this.colour.getHexString() + '/' + number;
    if (key !== this.shirtKey) {
      this.material.map?.dispose();
      this.material.map = shirtMap(this.colour, number);
      this.material.needsUpdate = true;
      this.shirtKey = key;
    }
  }

  /** Draw one limb part, recoloured and thicker while a potential-risk action loads it. */
  limb(part, start, end, radius, colour, from = 0, to = 1) {
    const level = this.load?.limbs.includes(part) ? this.load.level : null;
    this.segment(start, end, level ? radius * 1.28 : radius, level ? LOAD[level] : colour, from, to);
  }

  /**
   * Transform only complete points. Quality overrides the kit colour for unknown and low-confidence samples.
   * A load ({level, limbs}) recolours the limbs that carry a potential-risk action.
   */
  update(sample, colour, number, load = null) {
    this.load = load;
    const confidence = sample?.pose?.pose_confidence;
    this.unknownConfidence = !Number.isFinite(confidence);
    this.lowConfidence = !this.unknownConfidence && confidence < 50;
    this.colour.set(this.lowConfidence ? '#c8b79c' : this.unknownConfidence ? '#9eaaa8' : colour);
    this.shorts.copy(this.colour).multiplyScalar(.52);
    let first = null, top = -Infinity;
    for (const name of NAMES) {
      const point = sample?.skeleton?.[name];
      this.joints[name] = null;
      if (!Array.isArray(point) || !Number.isFinite(point[0]) ||
        !Number.isFinite(point[1]) || !Number.isFinite(point[2])) continue;
      const joint = this.positions[name].set(point[0], point[2], -point[1]);
      this.joints[name] = joint;
      first ??= joint;
      top = Math.max(top, joint.y);
    }
    this.group.visible = false;
    if (!first) return false;
    const p = this.joints;
    this.center.copy(p.midHip || first);
    this.labelPosition.set(this.center.x, top + .32, this.center.z);
    this.limbs.count = 0;
    this.torso(number);
    this.segment(p.neck, p.nose, .073, GRAPHITE);
    this.segment(p.lShoulder, p.rShoulder, .103, this.colour);
    this.segment(p.lHip, p.rHip, .131, this.shorts);
    if (!this.shirt.visible) this.segment(p.neck, p.midHip, .125, this.colour);
    for (const side of ['l', 'r']) {
      const shoulder = p[side + 'Shoulder'], elbow = p[side + 'Elbow'], wrist = p[side + 'Wrist'];
      const hip = p[side + 'Hip'], knee = p[side + 'Knee'], ankle = p[side + 'Ankle'];
      this.limb(side + 'UpperArm', shoulder, elbow, .065, GRAPHITE);
      this.limb(side + 'UpperArm', shoulder, elbow, .09, this.colour, 0, .56);
      this.segment(shoulder, elbow, .075, TRIM, .51, .55);
      this.limb(side + 'Forearm', elbow, wrist, .052, GRAPHITE);
      this.limb(side + 'Thigh', hip, knee, .084, GRAPHITE);
      this.limb(side + 'Thigh', hip, knee, .112, this.shorts, 0, .59);
      this.limb(side + 'Shank', knee, ankle, .062, this.colour);
      this.segment(knee, ankle, .064, TRIM, .15, .24);
      this.segment(ankle, p[side + 'Heel'], .059, GRAPHITE);
      this.segment(p[side + 'Heel'], p[side + 'BigToe'], .065, BOOTS);
    }
    if (!this.limbs.count && !this.shirt.visible) return false;
    this.joint(p.nose, .109, GRAPHITE, .14);
    for (const side of ['l', 'r']) {
      this.joint(p[side + 'Shoulder'], .086, this.colour);
      this.joint(p[side + 'Elbow'], .052, GRAPHITE);
      this.joint(p[side + 'Wrist'], .045, GRAPHITE, .066);
      this.joint(p[side + 'Hip'], .105, this.shorts);
      this.joint(p[side + 'Knee'], .064, GRAPHITE);
      this.joint(p[side + 'Ankle'], .055, this.colour);
    }
    this.limbs.instanceMatrix.needsUpdate = true;
    this.limbs.instanceColor.needsUpdate = true;
    this.group.visible = true;
    return true;
  }

  /** Release per-instance buffers and the generated shirt number. */
  dispose() {
    this.material.map?.dispose();
    this.limbs.dispose();
  }
}
