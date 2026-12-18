import * as THREE from './vendor/three.module.min.js';

/** Reproducible grain and seating detail without loading images or affecting replay coordinates. */
function noise() {
  let state = 7811;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

/** Paint a local colour map once. The scene disposing the material also disposes the map. */
export function paint(width, height, draw) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  draw(canvas.getContext('2d'), width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

/** Project twelve ink panels onto the ball using the vertices of a regular icosahedron. */
export function ballMap() {
  const phi = (1 + Math.sqrt(5)) / 2;
  const centres = [];
  for (const a of [-1, 1]) for (const b of [-phi, phi]) {
    for (const point of [[0, a, b], [a, b, 0], [b, 0, a]]) {
      centres.push(new THREE.Vector3(...point).normalize());
    }
  }
  return paint(256, 128, (c, w, h) => {
    const point = new THREE.Vector3();
    c.fillStyle = '#ffffff';
    c.fillRect(0, 0, w, h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      point.setFromSphericalCoords(1, Math.PI * y / h, Math.PI * 2 * x / w);
      let first = -1, second = -1;
      for (const centre of centres) {
        const dot = point.dot(centre);
        if (dot > first) { second = first; first = dot; }
        else if (dot > second) second = dot;
      }
      if (first - second < .29) continue;
      c.fillStyle = first - second > .33 ? '#0a2c22' : '#a9bec3';
      c.fillRect(x, y, 1, 1);
    }
  });
}

/** Soft contact shadow, shared across every measured body. */
export function shadowMap() {
  return paint(64, 64, c => {
    const shadow = c.createRadialGradient(32, 32, 0, 32, 32, 32);
    shadow.addColorStop(0, 'rgba(0,14,24,.65)');
    shadow.addColorStop(1, 'rgba(0,14,24,0)');
    c.fillStyle = shadow;
    c.fillRect(0, 0, 64, 64);
  });
}

/** Paint the standard pitch markings around the origin of a context already scaled to metres. */
function markings(c, length, width) {
  const l = length / 2, b = width / 2;
  c.fillStyle = c.strokeStyle = '#e6f4e3';
  c.lineWidth = .135;
  c.strokeRect(-l, -b, length, width);
  c.beginPath();
  c.moveTo(0, -b);
  c.lineTo(0, b);
  c.stroke();
  /** Mark a spot or an arc around a pitch coordinate. */
  const arc = (x, y, radius, start = 0, end = Math.PI * 2) => {
    c.beginPath();
    c.arc(x, y, radius, start, end);
    if (radius < .2) c.fill();
    else c.stroke();
  };
  arc(0, 0, 9.15);
  arc(0, 0, .15);
  const d = Math.acos(5.5 / 9.15);
  for (const sign of [-1, 1]) {
    c.save();
    c.scale(sign, 1);
    c.strokeRect(-l, -20.16, 16.5, 40.32);
    c.strokeRect(-l, -9.16, 5.5, 18.32);
    arc(-l + 11, 0, .15);
    arc(-l + 11, 0, 9.15, -d, d);
    arc(-l, -b, 1, 0, Math.PI / 2);
    arc(-l, b, 1, -Math.PI / 2, 0);
    c.restore();
  }
}

/** Transparent sheet with the markings only, one metre larger than the pitch. */
export function lineMap(length, width) {
  return paint(2048, 1330, (c, w, h) => {
    c.translate(w / 2, h / 2);
    c.scale(w / (length + 1), h / (width + 1));
    markings(c, length, width);
  });
}

/** Draw the field in pitch metres with a run-off area, mown stripes and weathered paint. */
function turf(length, width) {
  return paint(2048, 1536, (c, w, h) => {
    const random = noise(), l = length / 2, b = width / 2;
    c.translate(w / 2, h / 2);
    c.scale(w / (length + 18), h / (width + 18));
    const wash = c.createRadialGradient(0, 0, 6, 0, 0, Math.hypot(l, b));
    wash.addColorStop(0, '#498d52');
    wash.addColorStop(.7, '#328053');
    wash.addColorStop(1, '#1e5745');
    c.fillStyle = wash;
    c.fillRect(-l - 9, -b - 9, length + 18, width + 18);
    c.fillStyle = 'rgba(204,244,142,.115)';
    for (let i = 0; i < 14; i += 2) c.fillRect(-l + i * length / 14, -b - 2, length / 14, width + 4);
    c.fillStyle = 'rgba(0,28,47,.055)';
    for (let i = 0; i < 10; i += 2) c.fillRect(-l - 2, -b + i * width / 10, length + 4, width / 10);
    markings(c, length, width);
    const pixels = c.getImageData(0, 0, w, h);
    for (let i = 0; i < pixels.data.length; i += 4) {
      const shade = Math.floor(random() * 24) - 12;
      pixels.data[i] += shade;
      pixels.data[i + 1] += shade;
      pixels.data[i + 2] += shade;
    }
    c.putImageData(pixels, 0, 0);
  });
}

/** A repeating spectator texture with aisles, rows, access tunnels and subdued highlights. */
function stands() {
  return paint(1024, 192, (c, w, h) => {
    const random = noise();
    c.fillStyle = '#0c2a20';
    c.fillRect(0, 0, w, h);
    const palette = ['#24493b', '#16352a', '#89959f', '#3a6150', '#1b3f32', '#558280', '#bfc6c3', '#5a4645'];
    for (let x = 0; x < w; x += 256) {
      for (let y = 0; y < h; y += 10) {
        c.fillStyle = '#234a3c';
        c.fillRect(x, y, 14, 8);
        c.fillStyle = '#041a12';
        c.fillRect(x + 14, y, 242, 3);
        for (let j = 14; j < 250; j += 6) {
          const top = y + random() * 4;
          c.fillStyle = palette[Math.floor(random() * palette.length)];
          c.fillRect(x + j, top, 5, 7);
          c.fillStyle = random() > .99 ? '#ffffff' : '#5c7d6c';
          c.fillRect(x + j + 1, top - 3, 3, 3);
        }
      }
      c.fillStyle = '#2c5546';
      c.fillRect(x + 105, h - 40, 50, 40);
      c.fillStyle = '#04170f';
      c.fillRect(x + 109, h - 34, 42, 34);
      c.fillStyle = '#ffd23f';
      c.fillRect(x + 122, h - 38, 14, 2);
    }
    const shade = c.createLinearGradient(0, 0, 0, h);
    shade.addColorStop(0, '#04170feb');
    shade.addColorStop(1, '#0a2c2222');
    c.fillStyle = shade;
    c.fillRect(0, 0, w, h);
  });
}

/** Rounded perimeter following all four touchlines, sampled at the same vertices for each tier. */
function perimeter(l, b, offset, y) {
  const points = [];
  for (let i = 0; i < 4; i++) {
    const x = i === 0 || i === 3 ? l - 5 : 5 - l, z = i < 2 ? b - 5 : 5 - b;
    for (let j = 0; j <= 10; j++) {
      const a = (i + j / 10) * Math.PI / 2;
      points.push([x + (offset + 5) * Math.cos(a), y, z + (offset + 5) * Math.sin(a)]);
    }
  }
  points.push(points[0]);
  return points;
}

/** Link two stepped rings, assigning texture coordinates by distance so the end stands have the same scale. */
function tier(l, b, from, to, scale) {
  const a = perimeter(l, b, ...from), z = perimeter(l, b, ...to);
  const vertices = [], uv = [], indices = [];
  let u = 0;
  for (let i = 0; i < a.length; i++) {
    if (i) {
      const k = i * 2;
      u += Math.hypot(a[i][0] - a[i - 1][0], a[i][2] - a[i - 1][2]) / scale;
      indices.push(k - 2, k, k - 1, k, k + 1, k - 1);
    }
    vertices.push(...a[i], ...z[i]);
    uv.push(u, 0, u, 1);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geometry.setIndex(indices);
  return geometry;
}

/** Construct the synthetic ground and bowl in metres. Only the pitch dimensions come from match metadata. */
export function buildStadium(length, width) {
  const group = new THREE.Group(), l = length / 2, b = width / 2;
  /** Add flat-lit, opaque scenery. All textures live under this disposable group. */
  const mesh = (geometry, color, map = null) => {
    const object = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color, map }));
    group.add(object);
    return object;
  };
  const field = mesh(new THREE.PlaneGeometry(length + 18, width + 18), '#ffffff', turf(length, width));
  field.rotation.x = -Math.PI / 2;
  const fans = stands();
  const ribbon = paint(1024, 64, c => {
    c.fillStyle = '#0b3b2c';
    c.fillRect(0, 0, 1024, 64);
    c.font = '800 expanded 38px Archivo, sans-serif';
    for (let i = 0; i < 3; i++) {
      c.fillStyle = i === 1 ? '#ffd23f' : '#f4f6ec';
      c.fillText('Pose2Pitch', 35 + 340 * i, 45);
      c.fillRect(295 + 340 * i, 25, 16, 16);
    }
  });
  const lamps = paint(512, 64, c => {
    c.fillStyle = '#14382b';
    c.fillRect(0, 0, 512, 64);
    for (let i = 0; i < 9; i++) {
      c.shadowColor = '#fff3c4';
      c.shadowBlur = 20;
      c.fillStyle = '#faffff';
      for (let j = 0; j < 3; j++) c.fillRect(26 + i * 23, 8 + j * 17, 19, 14);
    }
  });
  /** Install a continuous ring of seating, sponsor ribbon or architecture. */
  const band = (from, to, color, texture, scale = 1) => {
    if (texture) texture.wrapS = THREE.RepeatWrapping;
    return mesh(tier(l, b, from, to, scale), color, texture);
  };
  band([5, -.5], [5, 1], '#ffffff', ribbon, 18);
  band([5, 1], [8, 1.4], '#0e2b21');
  band([8, 1.4], [19, 8.5], '#f4f6ec', fans, 70);
  band([19, 8.5], [19, 10.1], '#0a2c22');
  band([19, 10.1], [19, 11], '#dfe8da', ribbon, 24);
  band([19, 11], [30, 20], '#a9c2b4', fans, 74);
  band([30, 20], [30, 24], '#04170f');
  band([30, 24], [8, 22], '#0a2c22');
  band([8, 22], [8, 23.1], '#ffffff', lamps, 12);
  band([8, 23.1], [8, 23.3], '#f4f6ec');

  // White tubes preserve the posts and crossbar from a pitch-level perspective, even at oblique angles.
  const net = [];
  /** Connect consecutive points behind the goal mouth with net strands. */
  const strand = (...points) => {
    for (let i = 1; i < points.length; i++) net.push(...points[i - 1], ...points[i]);
  };
  for (const sign of [-1, 1]) {
    const x = sign * l, back = sign * (l + 2);
    for (const edge of [-3.66, 3.66]) {
      mesh(new THREE.CylinderGeometry(.065, .065, 2.44, 8), '#ffffff').position.set(x, 1.22, edge);
      for (let i = 0; i <= 10; i++) {
        const px = x + sign * i / 5;
        strand([px, 0, edge], [px, 2.44, edge], [px, 2.44, -edge]);
      }
      const flagX = x, flagZ = Math.sign(edge) * b;
      mesh(new THREE.CylinderGeometry(.022, .022, 1.5, 6), '#faf7d4').position.set(flagX, .75, flagZ);
      mesh(new THREE.BoxGeometry(.37, .25, .02), '#ffe382').position.set(flagX - .18, 1.37, flagZ);
    }
    const bar = mesh(new THREE.CylinderGeometry(.065, .065, 7.45, 8), '#ffffff');
    bar.rotation.x = Math.PI / 2;
    bar.position.set(x, 2.44, 0);
    for (let i = 0; i <= 36; i++) {
      const z = i * 7.32 / 36 - 3.66;
      strand([x, 2.44, z], [back, 2.44, z], [back, 0, z]);
    }
    for (let i = 0; i <= 12; i++) {
      const y = 2.44 * i / 12;
      strand([x, y, -3.66], [back, y, -3.66], [back, y, 3.66], [x, y, 3.66]);
    }
  }
  const lines = new THREE.BufferGeometry();
  lines.setAttribute('position', new THREE.Float32BufferAttribute(net, 3));
  group.add(new THREE.LineSegments(lines,
    new THREE.LineBasicMaterial({ color: '#e5f7fb', transparent: true, opacity: .24 })));
  return group;
}

/** Dispose of the static scenery and its shared colour maps on dimension changes or teardown. */
export function releaseStadium(group) {
  if (!group) return;
  const textures = new Set();
  group.traverse(object => {
    object.geometry?.dispose();
    if (object.material?.map) textures.add(object.material.map);
    object.material?.dispose();
  });
  textures.forEach(texture => texture.dispose());
  group.removeFromParent();
}
