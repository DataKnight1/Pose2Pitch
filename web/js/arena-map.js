import {located} from './arena-frame.js';

/** A clickable overhead overview that scales from the inset to the non-WebGL pitch. Positive Y is up. */
export class ArenaMap {
  /** Install a single hit target using CSS pixels, separate from the renderer backing resolution. */
  constructor(canvas, select, signal) {
    this.canvas = canvas;
    this.hits = [];
    canvas.addEventListener('click', event => {
      const rect = canvas.getBoundingClientRect();
      let nearest = null, distance = this.large ? 26 : 13;
      for (const point of this.hits) {
        const d = Math.hypot(event.clientX - rect.left - point.x, event.clientY - rect.top - point.y);
        if (d < distance) { nearest = point.id; distance = d; }
      }
      if (nearest != null) select(nearest);
    }, {signal});
  }

  /** Cache metadata once per match. The shirt number and colours are always provider values. */
  setMeta(meta) {
    this.meta = meta;
    this.players = new Map(meta.players.map(p => [p.player_id, p]));
    this.teams = new Map(meta.teams.map(t => [t.team_id, t]));
  }

  /**
   * Draw the actual pitch extents, players, selection and ball, retaining source detection states.
   * `squares` holds the grid size and one CSS colour per cell, row by row from the lowest y.
   */
  draw(frame, selected, large, squares = null) {
    this.large = large;
    const {canvas, meta} = this;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpr)) canvas.width = Math.round(w * dpr);
    if (canvas.height !== Math.round(h * dpr)) canvas.height = Math.round(h * dpr);
    const c = canvas.getContext('2d');
    const length = meta.pitch_length, width = meta.pitch_width;
    const pad = large ? 36 : 8;
    const scale = Math.min((w - pad * 2) / length, (h - pad * 2) / width);
    if (scale <= 0) return;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, h);
    c.save();
    c.translate(w / 2, h / 2);
    c.scale(scale, -scale);
    c.lineWidth = (large ? 1.6 : 1) / scale;
    c.strokeStyle = large ? '#bde0cf' : '#92ada5';
    const l = length / 2, a = width / 2;
    if (squares) {
      const {columns, rows, colours} = squares, dx = length / columns, dy = width / rows, gap = 1 / scale;
      colours.forEach((colour, i) => {
        c.fillStyle = colour;
        c.fillRect(-l + (i % columns) * dx, -a + Math.floor(i / columns) * dy, dx - gap, dy - gap);
      });
    } else if (large) for (let i = 0; i < 14; i++) {
      c.fillStyle = i % 2 ? '#174535' : '#143d32';
      c.fillRect(-l + i * length / 14, -a, length / 14, width);
    }
    c.strokeRect(-l, -a, length, width);
    c.beginPath();
    c.moveTo(0, -a); c.lineTo(0, a); c.moveTo(9.15, 0); c.arc(0, 0, 9.15, 0, 2 * Math.PI); c.stroke();
    for (const side of [-1, 1]) {
      c.strokeRect(side * l, -20.16, -side * 16.5, 40.32);
      c.strokeRect(side * l, -9.16, -side * 5.5, 18.32);
      c.strokeRect(side * l, -3.66, side * 2, 7.32);
      if (large) {
        const start = side === 1 ? Math.PI : 0;
        const arc = Math.acos(5.5 / 9.15);
        c.beginPath(); c.arc(side * (l - 11), 0, 9.15, start - arc, start + arc); c.stroke();
      }
    }
    c.restore();
    this.hits = [];
    const radius = large ? Math.min(12, Math.max(6, scale * 1.35)) : 3.2;
    c.font = 'bold ' + Math.round(radius * 1.15) + 'px system-ui';
    c.textAlign = 'center'; c.textBaseline = 'middle';
    for (const actor of frame.players) {
      if (!located(actor)) continue;
      const player = this.players.get(actor.player_id), team = this.teams.get(player?.team_id);
      const x = w / 2 + scale * actor.x, y = h / 2 - scale * actor.y;
      this.hits.push({x, y, id: actor.player_id});
      if (actor.player_id === selected) {
        c.lineWidth = 2; c.strokeStyle = '#83f6bf'; c.beginPath();
        c.arc(x, y, radius + 3, 0, 2 * Math.PI); c.stroke();
      }
      c.lineWidth = 1; c.strokeStyle = '#062019';
      c.fillStyle = team?.jersey_color || '#c7ccd5';
      c.globalAlpha = actor.is_detected ? 1 : .55;
      c.beginPath(); c.arc(x, y, radius, 0, 2 * Math.PI); c.fill(); c.stroke();
      c.globalAlpha = 1;
      if (large && player?.number != null) {
        c.fillStyle = team?.number_color || '#062019';
        c.fillText(String(player.number), x, y);
      }
    }
    if (located(frame.ball)) {
      c.fillStyle = '#ffe771'; c.strokeStyle = '#0c3427'; c.lineWidth = 1.5;
      c.beginPath();
      c.arc(w / 2 + scale * frame.ball.x, h / 2 - scale * frame.ball.y, large ? 6 : 4, 0, 2 * Math.PI);
      c.fill(); c.stroke();
    }
  }
}
