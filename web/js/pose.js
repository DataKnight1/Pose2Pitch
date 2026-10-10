import { PoseViewer } from './pose3d.js';

const viewers = new WeakMap();

// Existing callers can keep passing a joint map. For uncertainty, pass
// {joints: snapshot.skeleton, ...snapshot.pose} without changing this signature.
export function drawPose(canvas, skeleton, view = 'front', mini = false) {
  if (!canvas) return;
  let viewer = viewers.get(canvas);
  if (!viewer || viewer.mini !== mini) {
    viewer?.dispose();
    viewer = new PoseViewer(canvas, mini);
    viewers.set(canvas, viewer);
  }
  viewer.update(skeleton, view);
}

// An explicit preset action resets the camera even if the same preset was
// already selected. Repeated drawPose calls preserve manual orbit and zoom.
export function setPoseView(canvas, view = '3d') {
  viewers.get(canvas)?.setView(view);
}

/** Disposes the PoseViewer attached to this canvas, if any, and forgets it. */
export function disposePose(canvas) {
  viewers.get(canvas)?.dispose();
  viewers.delete(canvas);
}

/** Sizes the canvas backing store for devicePixelRatio and returns a DPR-scaled 2D context with CSS width/height. */
function prep(canvas) {
  const dpr = window.devicePixelRatio || 1, r = canvas.getBoundingClientRect();
  canvas.width = Math.max(1, r.width * dpr);
  canvas.height = Math.max(1, r.height * dpr);
  const c = canvas.getContext('2d');
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  return {c, w: r.width, h: r.height};
}
/**
 * Draws a 2D orientation compass in degrees (pitch +X right, +Y down): lateral shoulder/hip line (body_axis_deg - 90),
 * arrows to the ball and relevant attacker, the facing arrow plus a dashed opposite arrow when facing is ambiguous,
 * and a confidence/resolution-method label. facingInfo may also be a bare facing angle.
 */
export function drawOrientation(canvas, facingInfo, context) {
  const { c, w, h } = prep(canvas);
  if (!w || !h) return;
  c.clearRect(0, 0, w, h);

  // Background
  c.fillStyle = '#0a1e16';
  c.fillRect(0, 0, w, h);

  const cx = w / 2;
  const cy = h / 2;
  const r = Math.min(w, h) * 0.38;

  // Outer compass ring
  c.strokeStyle = 'rgba(76, 175, 125, 0.30)';
  c.lineWidth = 1.2;
  c.beginPath();
  c.arc(cx, cy, r, 0, Math.PI * 2);
  c.stroke();

  // Crosshairs
  c.strokeStyle = 'rgba(76, 175, 125, 0.18)';
  c.lineWidth = 1;
  c.beginPath();
  c.moveTo(cx - r - 4, cy);
  c.lineTo(cx + r + 4, cy);
  c.moveTo(cx, cy - r - 4);
  c.lineTo(cx, cy + r + 4);
  c.stroke();

  // Cardinal direction ticks & labels
  c.fillStyle = 'rgba(175, 220, 195, 0.6)';
  c.font = '600 9px Segoe UI, system-ui, sans-serif';
  c.textAlign = 'center';
  c.textBaseline = 'middle';
  c.fillText('+X', cx + r + 11, cy);
  c.fillText('-X', cx - r - 11, cy);
  c.fillText('+Y', cx, cy + r + 9);
  c.fillText('-Y', cx, cy - r - 9);

  // Helper: arrow from center
  const drawArrow = (deg, color, len, width = 2, dashed = false) => {
    if (deg == null) return;
    // In pitch coordinates, +X is right (0 deg), +Y is down (90 deg in screen coords, or up if inverted)
    const rad = (deg * Math.PI) / 180.0;
    const ex = cx + Math.cos(rad) * len;
    const ey = cy + Math.sin(rad) * len;

    c.save();
    c.strokeStyle = color;
    c.fillStyle = color;
    c.lineWidth = width;
    if (dashed) c.setLineDash([3, 3]);

    c.beginPath();
    c.moveTo(cx, cy);
    c.lineTo(ex, ey);
    c.stroke();

    // Arrowhead
    const headLen = 6;
    const a1 = rad + Math.PI - 0.45;
    const a2 = rad + Math.PI + 0.45;
    c.setLineDash([]);
    c.beginPath();
    c.moveTo(ex, ey);
    c.lineTo(ex + Math.cos(a1) * headLen, ey + Math.sin(a1) * headLen);
    c.lineTo(ex + Math.cos(a2) * headLen, ey + Math.sin(a2) * headLen);
    c.closePath();
    c.fill();
    c.restore();
  };

  const facingDeg = facingInfo?.facing_deg ?? (typeof facingInfo === 'number' ? facingInfo : null);
  const bodyAxis = facingInfo?.body_axis_deg;
  const bearingBall = context?.bearing_to_ball_deg;
  const bearingAttacker = context?.bearing_to_attacker_deg;

  // 1. Lateral shoulder/hip axis (dashed white/grey line through center)
  if (bodyAxis != null) {
    const latRad = ((bodyAxis - 90.0) * Math.PI) / 180.0;
    c.save();
    c.strokeStyle = 'rgba(215, 235, 245, 0.35)';
    c.lineWidth = 1.2;
    c.setLineDash([2, 3]);
    c.beginPath();
    c.moveTo(cx - Math.cos(latRad) * (r * 0.7), cy - Math.sin(latRad) * (r * 0.7));
    c.lineTo(cx + Math.cos(latRad) * (r * 0.7), cy + Math.sin(latRad) * (r * 0.7));
    c.stroke();
    c.restore();
  }

  // 2. Vector to Ball (Red)
  if (bearingBall != null) {
    drawArrow(bearingBall, '#ff6e76', r * 0.85, 2);
  }

  // 3. Vector to Relevant Attacker (Orange)
  if (bearingAttacker != null) {
    drawArrow(bearingAttacker, '#ffa942', r * 0.72, 1.8, true);
  }

  // 4. Body Facing Vector (Bright Cyan)
  if (facingDeg != null) {
    drawArrow(facingDeg, '#42d5ff', r * 0.95, 2.6);
    if (facingInfo?.is_ambiguous) drawArrow(facingDeg + 180, '#42d5ff', r * 0.95, 1.6, true);
  }

  // Player center dot
  c.fillStyle = '#ffffff';
  c.beginPath();
  c.arc(cx, cy, 3.5, 0, Math.PI * 2);
  c.fill();
  c.strokeStyle = '#06131c';
  c.lineWidth = 1;
  c.stroke();

  // Method status tag
  const method = facingInfo?.resolution_method || 'axis';
  const conf = facingInfo?.orientation_confidence;
  c.fillStyle = conf && conf >= 70 ? '#46e398' : '#e6b840';
  c.font = '600 9px Segoe UI, system-ui, sans-serif';
  c.textAlign = 'left';
  c.fillText(conf != null ? `${conf.toFixed(0)}% • ${method}` : method, 8, 14, Math.max(1, w - 16));
  if (facingInfo?.is_ambiguous && facingDeg != null) c.fillText('180-degree ambiguity', 8, h - 10, Math.max(1, w - 16));
}
