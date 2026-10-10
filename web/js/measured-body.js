import * as THREE from './vendor/three.module.min.js';

const LINKS = [
  ['neck','nose',.07], ['neck','lShoulder',.09], ['neck','rShoulder',.09],
  ['lShoulder','lElbow',.075], ['lElbow','lWrist',.055],
  ['rShoulder','rElbow',.075], ['rElbow','rWrist',.055],
  ['neck','midHip',.09], ['midHip','lHip',.09], ['midHip','rHip',.09],
  ['lHip','lKnee',.1], ['lKnee','lAnkle',.065], ['rHip','rKnee',.1], ['rKnee','rAnkle',.065],
  ['lAnkle','lHeel',.05], ['rAnkle','rHeel',.05],
  ['lHeel','lBigToe',.055], ['rHeel','rBigToe',.055],
  ['lBigToe','lSmallToe',.04], ['rBigToe','rSmallToe',.04],
];
const NAMES = [...new Set(LINKS.flatMap(([a,b]) => [a,b]))];
/** True when p is an array whose first three entries (x, y, z in metres) are finite numbers. */
const valid = p => Array.isArray(p) && p.length >= 3 && p.slice(0,3).every(v => typeof v === 'number' && Number.isFinite(v));
const UP = new THREE.Vector3(0,1,0);

/** Articulated display geometry only: no animation clips, inverse kinematics or inferred joints. */
export class MeasuredBody {
  /** Builds a hidden group of instanced bones, joints and a torso quad; owner tracks the geometry and materials. */
  constructor(owner) {
    if (!owner.bodyGeometry) owner.bodyGeometry = {
      bone: owner.geometry(new THREE.CylinderGeometry(1,1,1,8)),
      joint: owner.geometry(new THREE.SphereGeometry(1,10,8)),
    };
    this.group = new THREE.Group();
    this.material = owner.material(new THREE.MeshStandardMaterial({roughness:.8, side:THREE.DoubleSide}));
    this.jointMaterial = owner.material(new THREE.MeshStandardMaterial({color:'#d9e5e2', roughness:.8}));
    this.bones = new THREE.InstancedMesh(owner.bodyGeometry.bone, this.material, LINKS.length);
    this.joints = new THREE.InstancedMesh(owner.bodyGeometry.joint, this.jointMaterial, NAMES.length);
    // World-space joints move across the pitch; static instance bounding spheres would cull valid bodies.
    this.bones.frustumCulled = this.joints.frustumCulled = false;
    const torso = owner.geometry(new THREE.BufferGeometry());
    torso.setAttribute('position', new THREE.BufferAttribute(new Float32Array(18),3));
    this.torso = new THREE.Mesh(torso,this.material);
    this.torso.frustumCulled = false;
    this.group.add(this.bones,this.joints,this.torso);
    this.group.visible = false;
    this.transform = new THREE.Object3D();
    this.start = new THREE.Vector3(); this.end = new THREE.Vector3(); this.delta = new THREE.Vector3();
    this.center = new THREE.Vector3(); this.labelPosition = new THREE.Vector3();
  }

  /**
   * Places bones, joints and the torso quad from the valid skeleton joints only (source XYZ in metres drawn as
   * Three.js (x, z, -y)); amber below 50% pose_confidence, grey when confidence is unknown. Also sets center
   * (midHip or first valid joint) and a label anchor 0.3 m above the highest joint. Returns whether any bone is drawn.
   */
  update(sample, color) {
    const points = sample?.skeleton || {};
    const confidence = sample?.pose?.pose_confidence;
    this.lowConfidence = typeof confidence === 'number' && confidence < 50;
    this.unknownConfidence = !Number.isFinite(confidence) || confidence === null;
    this.material.color.set(this.lowConfidence ? '#f3bd72' : this.unknownConfidence ? '#9eaaa8' : color);
    this.jointMaterial.color.set(this.lowConfidence ? '#f3bd72' : '#d9e5e2');
    let count = 0;
    for (const [a,b,radius] of LINKS) {
      if (!valid(points[a]) || !valid(points[b])) continue;
      this.start.set(points[a][0],points[a][2],-points[a][1]);
      this.end.set(points[b][0],points[b][2],-points[b][1]);
      this.delta.copy(this.end).sub(this.start);
      const length = this.delta.length();
      if (length < .0001) continue;
      this.transform.position.copy(this.start).add(this.end).multiplyScalar(.5);
      this.transform.quaternion.setFromUnitVectors(UP,this.delta.multiplyScalar(1/length));
      this.transform.scale.set(radius,length,radius);
      this.transform.updateMatrix();
      this.bones.setMatrixAt(count++,this.transform.matrix);
    }
    this.boneCount = count;
    this.bones.count = count;
    this.bones.instanceMatrix.needsUpdate = true;
    count = 0;
    this.transform.quaternion.identity();
    for (const name of NAMES) {
      const p = points[name];
      if (!valid(p)) continue;
      this.transform.position.set(p[0],p[2],-p[1]);
      this.transform.scale.setScalar(name === 'nose' ? .135 : .07);
      this.transform.updateMatrix();
      this.joints.setMatrixAt(count++,this.transform.matrix);
    }
    this.joints.count = count;
    this.joints.instanceMatrix.needsUpdate = true;
    const measured = NAMES.map(name => points[name]).filter(valid);
    if (measured.length) {
      const root = valid(points.midHip) ? points.midHip : measured[0];
      this.center.set(root[0],root[2],-root[1]);
      this.labelPosition.set(root[0],Math.max(...measured.map(p => p[2])) + .3,-root[1]);
    }
    const corners = ['lShoulder','rShoulder','lHip','rHip'];
    this.torso.visible = corners.every(name => valid(points[name]));
    if (this.torso.visible) {
      const positions = this.torso.geometry.attributes.position;
      [0,1,2,1,3,2].forEach((corner,index) => {
        const p = points[corners[corner]];
        positions.setXYZ(index,p[0],p[2],-p[1]);
      });
      positions.needsUpdate = true;
      this.torso.geometry.computeVertexNormals();
    }
    this.group.visible = this.boneCount > 0;
    return this.group.visible;
  }
}
