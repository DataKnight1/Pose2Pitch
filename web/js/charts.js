/** Sizes the canvas to its CSS box x devicePixelRatio; returns the scaled 2D context and CSS width/height. */
function prep(canvas) {
  const dpr = window.devicePixelRatio || 1, r = canvas.getBoundingClientRect();
  canvas.width = Math.max(1, r.width * dpr);
  canvas.height = Math.max(1, r.height * dpr);
  const c = canvas.getContext('2d');
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  return {c, w: r.width, h: r.height};
}

/** Draws the 0-100 readiness line (broken at nulls and gaps over 1.5 s), current-time marker and m:ss labels. */
export function drawTimeline(canvas, points, currentMs, startMs, endMs) {
  const {c, w, h} = prep(canvas);
  if (!w || !h) return;
  c.clearRect(0, 0, w, h);
  const pad = {l: 34, r: 16, t: 12, b: 24};
  const min = startMs ?? points?.[0]?.timestamp_ms ?? Math.max(0, currentMs - 30000);
  const max = endMs ?? points?.at(-1)?.timestamp_ms ?? currentMs;
  /** Maps a timestamp (ms) in [min, max] to canvas x inside the padding. */
  const x = t => pad.l + (t - min) / Math.max(1, max - min) * (w - pad.l - pad.r);
  /** Maps a readiness value (0-100) to canvas y, with 100 at the top. */
  const y = v => pad.t + (100 - v) / 100 * (h - pad.t - pad.b);
  c.strokeStyle = '#39434b'; c.font = '11px Archivo, system-ui, sans-serif'; c.fillStyle = '#a7b3ba';
  for (let v = 0; v <= 100; v += 25) {
    c.beginPath(); c.moveTo(pad.l, y(v)); c.lineTo(w - pad.r, y(v)); c.stroke();
    c.fillText(String(v), 7, y(v) + 3);
  }
  if (!points?.length) {
    c.textAlign = 'center'; c.fillText('No pose samples in this window', w / 2, h / 2);
  } else {
    c.strokeStyle = '#43c9ff'; c.lineWidth = 2; c.beginPath();
    let previous = null;
    for (const p of points) {
      if (p.readiness == null) { previous = null; continue; }
      if (previous == null || p.timestamp_ms - previous > 1500) c.moveTo(x(p.timestamp_ms), y(p.readiness));
      else c.lineTo(x(p.timestamp_ms), y(p.readiness));
      previous = p.timestamp_ms;
    }
    c.stroke();
  }
  if (currentMs >= min && currentMs <= max) {
    c.strokeStyle = '#f3cf4e'; c.setLineDash([4, 4]); c.beginPath();
    c.moveTo(x(currentMs), pad.t); c.lineTo(x(currentMs), h - pad.b); c.stroke(); c.setLineDash([]);
  }
  /** Formats a time in ms as m:ss. */
  const label = t => `${Math.floor(t / 60000)}:${String(Math.floor(t / 1000) % 60).padStart(2, '0')}`;
  c.fillStyle = '#a7b3ba'; c.textAlign = 'left'; c.fillText(label(min), pad.l, h - 7);
  c.textAlign = 'right'; c.fillText(label(max), w - pad.r, h - 7);
}
