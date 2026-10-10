import {playerName} from './identity.js';
import {Match3D} from './match3d.js';

/** Resizes the canvas backing store for devicePixelRatio and returns a DPR-scaled 2D context with CSS width/height. */
function dprCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(1, Math.round(rect.width * dpr));
  const h = Math.max(1, Math.round(rect.height * dpr));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, width: rect.width, height: rect.height };
}

/** Converts a #rgb or #rrggbb colour to an rgba() string with the given alpha; non-hex input falls back to blue. */
function rgba(hex, alpha) {
  if (!hex || !hex.startsWith('#')) return `rgba(90,180,230,${alpha})`;
  const raw = hex.slice(1);
  const full = raw.length === 3 ? raw.split('').map(c => c + c).join('') : raw;
  const n = parseInt(full, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}

/** Marker colour for a speed in m/s (thresholds 3.5, 5.5 and 7); grey when speed is not finite. */
function speedColor(speed) {
  if (!Number.isFinite(speed)) return '#8ea5b5';
  if (speed >= 7.0) return '#f05f65';
  if (speed >= 5.5) return '#f0c94a';
  if (speed >= 3.5) return '#4fd18b';
  return '#69b9ef';
}

/** Match pitch view: delegates 3D and POV to Match3D and falls back to a 2D canvas drawing of tracking positions. */
export class PitchRenderer {
  /** Stores view state ('3d' view, 'tracking' layer), creates the Match3D renderer and binds click selection. */
  constructor(canvas, onSelect) {
    this.canvas = canvas;
    this.onSelect = onSelect;
    this.view = '3d';
    this.layer = 'tracking';
    this.meta = null;
    this.frame = null;
    this.selectedId = null;
    this.selectedSnapshot = null;
    this.playerMap = new Map();
    this.teamMap = new Map();
    this.lastScreenPlayers = [];
    this.scene3d = new Match3D(canvas, onSelect);
    canvas.addEventListener('click', (e) => this.handleClick(e));
  }

  /** Stores match metadata and rebuilds player and team lookups keyed by numeric id. */
  setMeta(meta) {
    this.meta = meta;
    this.playerMap = new Map((meta.players || []).map(p => [Number(p.player_id), p]));
    this.teamMap = new Map((meta.teams || []).map(t => [Number(t.team_id), t]));
  }

  /** Sets the requested view and redraws. */
  setView(view) {
    this.view = view;
    this.draw();
  }

  /** Sets the overlay layer (default 'tracking') and redraws. */
  setLayer(layer) {
    this.layer = layer || 'tracking';
    this.draw();
  }

  /** Sets the selected player id (as a number) and redraws. */
  setSelected(playerId) {
    this.selectedId = Number(playerId);
    this.draw();
  }

  /** Stores the selected player's snapshot (facing and context overlays) and redraws. */
  setSelectedSnapshot(snapshot) {
    this.selectedSnapshot = snapshot;
    this.draw();
  }

  /** Stores the current tracking frame and redraws. */
  setFrame(frame) {
    this.frame = frame;
    this.draw();
  }

  /** Team metadata for a player id via the player lookup; null or undefined when unknown. */
  teamForPlayer(playerId) {
    const p = this.playerMap.get(Number(playerId));
    return p ? this.teamMap.get(Number(p.team_id)) : null;
  }

  /**
   * Transforms pitch metric coordinates (x: [-L/2, L/2], y: [-W/2, W/2]) to screen pixels.
   */
  transform(x, y, w, h) {
    const L = Number(this.meta?.pitch_length) || 105.0;
    const W = Number(this.meta?.pitch_width) || 68.0;

    const pad = 34;
    const scale = Math.max(.01, Math.min((w - 2 * pad) / L, (h - 2 * pad) / W));
    return { x: w / 2 + x * scale, y: h / 2 + y * scale };
  }

  /** Strokes a straight line between two pitch points given in metres. */
  drawLineMetric(ctx, x1, y1, x2, y2, w, h) {
    const p1 = this.transform(x1, y1, w, h);
    const p2 = this.transform(x2, y2, w, h);
    if (p1.clipped || p2.clipped) return;
    ctx.beginPath();
    ctx.moveTo(p1.x, p1.y);
    ctx.lineTo(p2.x, p2.y);
    ctx.stroke();
  }

  /** Draws a closed polygon from pitch points in metres, filling and/or stroking with the current styles. */
  drawPolyMetric(ctx, pts, w, h, fill = false, stroke = true) {
    const screenPts = pts.map(p => this.transform(p[0], p[1], w, h));
    if (screenPts.some(p => p.clipped)) return;
    ctx.beginPath();
    screenPts.forEach((p, i) => {
      if (i === 0) ctx.moveTo(p.x, p.y);
      else ctx.lineTo(p.x, p.y);
    });
    ctx.closePath();
    if (fill) ctx.fill();
    if (stroke) ctx.stroke();
  }

  /** Draws an arc (radius in metres, angles in radians) around a pitch point as a polyline of steps segments. */
  drawArcMetric(ctx, cx, cy, radius, startRad, endRad, steps, w, h, fill = false, stroke = true) {
    const pts = [];
    const span = endRad - startRad;
    for (let i = 0; i <= steps; i++) {
      const a = startRad + (i / steps) * span;
      pts.push([cx + radius * Math.cos(a), cy + radius * Math.sin(a)]);
    }
    const screenPts = pts.map(p => this.transform(p[0], p[1], w, h));
    if (screenPts.some(p => p.clipped)) return;
    ctx.beginPath();
    screenPts.forEach((p, i) => {
      if (i === 0) ctx.moveTo(p.x, p.y);
      else ctx.lineTo(p.x, p.y);
    });
    if (fill) ctx.fill();
    if (stroke) ctx.stroke();
  }

  /** Paints the turf, stripes and regulation markings (areas, spots, arcs, goal nets) for the metadata pitch size. */
  drawPitch(ctx, w, h) {
    const L = Number(this.meta?.pitch_length) || 105.0;
    const W = Number(this.meta?.pitch_width) || 68.0;
    const halfL = L / 2.0;
    const halfW = W / 2.0;

    // Pitch turf gradient
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, '#133a28');
    grad.addColorStop(0.5, '#0e3122');
    grad.addColorStop(1, '#082519');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    // Mowed turf alternating bands along pitch length
    const stripes = 10;
    const stripeWidth = L / stripes;
    for (let i = 0; i < stripes; i++) {
      const x1 = -halfL + i * stripeWidth;
      const x2 = x1 + stripeWidth;
      ctx.fillStyle = i % 2 === 0 ? 'rgba(255, 255, 255, 0.018)' : 'rgba(0, 0, 0, 0.022)';
      this.drawPolyMetric(
        ctx,
        [[x1, -halfW], [x2, -halfW], [x2, halfW], [x1, halfW]],
        w,
        h,
        true,
        false
      );
    }

    // Regulation line styles
    ctx.strokeStyle = 'rgba(235, 250, 242, 0.72)';
    ctx.lineWidth = 1.3;

    // 1. Boundary touchlines and goal lines
    this.drawPolyMetric(
      ctx,
      [
        [-halfL, -halfW],
        [halfL, -halfW],
        [halfL, halfW],
        [-halfL, halfW],
      ],
      w,
      h,
      false,
      true
    );

    // 2. Halfway line
    this.drawLineMetric(ctx, 0, -halfW, 0, halfW, w, h);

    // 3. Center circle (R = 9.15m) and center spot
    this.drawArcMetric(ctx, 0, 0, 9.15, 0, Math.PI * 2, 48, w, h);
    const cSpot = this.transform(0, 0, w, h);
    if (!cSpot.clipped) {
      ctx.fillStyle = 'rgba(235, 250, 242, 0.85)';
      ctx.beginPath();
      ctx.arc(cSpot.x, cSpot.y, 2.8, 0, Math.PI * 2);
      ctx.fill();
    }

    // 4. Left Penalty Area (18-yard box: 16.5m deep, 40.32m wide)
    this.drawPolyMetric(
      ctx,
      [
        [-halfL, -20.16],
        [-halfL + 16.5, -20.16],
        [-halfL + 16.5, 20.16],
        [-halfL, 20.16],
      ],
      w,
      h,
      false,
      true
    );

    // 5. Right Penalty Area
    this.drawPolyMetric(
      ctx,
      [
        [halfL, -20.16],
        [halfL - 16.5, -20.16],
        [halfL - 16.5, 20.16],
        [halfL, 20.16],
      ],
      w,
      h,
      false,
      true
    );

    // 6. Left Goal Area (6-yard box: 5.5m deep, 18.32m wide)
    this.drawPolyMetric(
      ctx,
      [
        [-halfL, -9.16],
        [-halfL + 5.5, -9.16],
        [-halfL + 5.5, 9.16],
        [-halfL, 9.16],
      ],
      w,
      h,
      false,
      true
    );

    // 7. Right Goal Area
    this.drawPolyMetric(
      ctx,
      [
        [halfL, -9.16],
        [halfL - 5.5, -9.16],
        [halfL - 5.5, 9.16],
        [halfL, 9.16],
      ],
      w,
      h,
      false,
      true
    );

    // 8. Penalty Spots (11m from goal line)
    const pSpotLeft = this.transform(-halfL + 11.0, 0, w, h);
    if (!pSpotLeft.clipped) {
      ctx.fillStyle = 'rgba(235, 250, 242, 0.85)';
      ctx.beginPath();
      ctx.arc(pSpotLeft.x, pSpotLeft.y, 2.5, 0, Math.PI * 2);
      ctx.fill();
    }
    const pSpotRight = this.transform(halfL - 11.0, 0, w, h);
    if (!pSpotRight.clipped) {
      ctx.fillStyle = 'rgba(235, 250, 242, 0.85)';
      ctx.beginPath();
      ctx.arc(pSpotRight.x, pSpotRight.y, 2.5, 0, Math.PI * 2);
      ctx.fill();
    }

    // 9. Penalty Arcs (the "D" outside the box, R = 9.15m)
    // cos(theta) = (16.5 - 11.0) / 9.15 = 5.5 / 9.15 ~= 0.601 -> theta ~= 0.926 rad (53 deg)
    const dAngle = Math.acos(5.5 / 9.15);
    this.drawArcMetric(ctx, -halfL + 11.0, 0, 9.15, -dAngle, dAngle, 24, w, h);
    this.drawArcMetric(ctx, halfL - 11.0, 0, 9.15, Math.PI - dAngle, Math.PI + dAngle, 24, w, h);

    // 10. Corner Arcs (R = 1.0m)
    this.drawArcMetric(ctx, -halfL, -halfW, 1.0, 0, Math.PI / 2, 8, w, h);
    this.drawArcMetric(ctx, -halfL, halfW, 1.0, -Math.PI / 2, 0, 8, w, h);
    this.drawArcMetric(ctx, halfL, -halfW, 1.0, Math.PI / 2, Math.PI, 8, w, h);
    this.drawArcMetric(ctx, halfL, halfW, 1.0, Math.PI, (3 * Math.PI) / 2, 8, w, h);

    // 11. Goal Nets (Width 7.32m, Depth 2.0m behind goal line)
    ctx.strokeStyle = 'rgba(200, 235, 220, 0.45)';
    this.drawPolyMetric(
      ctx,
      [
        [-halfL, -3.66],
        [-halfL - 2.0, -3.66],
        [-halfL - 2.0, 3.66],
        [-halfL, 3.66],
      ],
      w,
      h,
      false,
      true
    );
    this.drawPolyMetric(
      ctx,
      [
        [halfL, -3.66],
        [halfL + 2.0, -3.66],
        [halfL + 2.0, 3.66],
        [halfL, 3.66],
      ],
      w,
      h,
      false,
      true
    );
  }

  /**
   * Draws the frame with Match3D when it can; otherwise paints the 2D pitch, selected-player overlays (resolved facing
   * cone, lines to ball and relevant attacker), players and ball, with a notice when 3D was requested but unavailable.
   */
  draw() {
    if (this.scene3d.update({meta:this.meta, frame:this.frame, selectedId:this.selectedId,
      snapshot:this.selectedSnapshot, view:this.view, layer:this.layer})) return;
    const requestedView = this.view;
    this.view = '2d';
    this.canvas.dataset.matchRenderer = requestedView === '2d' ? '2d' : 'unavailable';
    const { ctx, width: w, height: h } = dprCanvas(this.canvas);
    ctx.clearRect(0, 0, w, h);
    this.drawPitch(ctx, w, h);
    this.lastScreenPlayers = [];

    if (!this.frame) { this.view = requestedView; return; }

    const selected = (this.frame.players || []).find(p => Number(p.player_id) === this.selectedId);
    const ball = this.frame.ball;
    const possessionId = ball?.possession_player_id == null ? null : Number(ball.possession_player_id);
    const possessionGroup = ball?.possession_group || null;

    // Selected Player Defensive Overlays (Cone, Facing Vector, Target Vectors)
    if (selected && selected.x != null && selected.y != null) {
      const s = this.transform(selected.x, selected.y, w, h);
      if (!s.clipped) {
        const snapCtx = this.selectedSnapshot?.context;
        const facingDeg = this.selectedSnapshot?.facing?.facing_deg;

        // 1. Body Facing Vector & Defensive Awareness Cone
        if (facingDeg != null && this.selectedSnapshot?.facing?.is_ambiguous === false) {
          const facingRad = (facingDeg * Math.PI) / 180.0;
          const coneLength = 14.0; // 14 meters in metric pitch units
          const halfAngle = (50.0 * Math.PI) / 180.0; // +/- 50 degree cone

          const c1 = this.transform(
            selected.x + coneLength * Math.cos(facingRad - halfAngle),
            selected.y + coneLength * Math.sin(facingRad - halfAngle),
            w,
            h
          );
          const c2 = this.transform(
            selected.x + coneLength * Math.cos(facingRad + halfAngle),
            selected.y + coneLength * Math.sin(facingRad + halfAngle),
            w,
            h
          );
          const fTip = this.transform(
            selected.x + 9.0 * Math.cos(facingRad),
            selected.y + 9.0 * Math.sin(facingRad),
            w,
            h
          );

          if (!c1.clipped && !c2.clipped) {
            // Defensive Awareness Cone Fill
            const coneGrad = ctx.createRadialGradient(s.x, s.y, 4, s.x, s.y, 90);
            coneGrad.addColorStop(0, 'rgba(56, 204, 255, 0.22)');
            coneGrad.addColorStop(1, 'rgba(56, 204, 255, 0.01)');
            ctx.fillStyle = coneGrad;
            ctx.beginPath();
            ctx.moveTo(s.x, s.y);
            ctx.lineTo(c1.x, c1.y);
            ctx.lineTo(c2.x, c2.y);
            ctx.closePath();
            ctx.fill();

            // Cone borders
            ctx.strokeStyle = 'rgba(74, 214, 255, 0.35)';
            ctx.lineWidth = 1;
            ctx.setLineDash([3, 3]);
            ctx.beginPath();
            ctx.moveTo(s.x, s.y);
            ctx.lineTo(c1.x, c1.y);
            ctx.moveTo(s.x, s.y);
            ctx.lineTo(c2.x, c2.y);
            ctx.stroke();
            ctx.setLineDash([]);
          }

          if (!fTip.clipped) {
            // Facing direction arrow
            ctx.strokeStyle = '#42d5ff';
            ctx.lineWidth = 2.4;
            ctx.beginPath();
            ctx.moveTo(s.x, s.y);
            ctx.lineTo(fTip.x, fTip.y);
            ctx.stroke();

            // Arrow tip dot
            ctx.fillStyle = '#42d5ff';
            ctx.beginPath();
            ctx.arc(fTip.x, fTip.y, 3.5, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        // 2. Vector to Ball
        if (ball && ball.x != null && ball.y != null) {
          const bPos = this.transform(ball.x, ball.y, w, h);
          if (!bPos.clipped) {
            ctx.strokeStyle = 'rgba(255, 110, 118, 0.65)';
            ctx.lineWidth = 1.3;
            ctx.setLineDash([4, 4]);
            ctx.beginPath();
            ctx.moveTo(s.x, s.y);
            ctx.lineTo(bPos.x, bPos.y);
            ctx.stroke();
            ctx.setLineDash([]);
          }
        }

        // 3. Vector to Relevant Attacker
        const relAttackerId = snapCtx?.relevant_attacker_id;
        if (relAttackerId != null) {
          const attacker = (this.frame.players || []).find(p => Number(p.player_id) === Number(relAttackerId));
          if (attacker && attacker.x != null && attacker.y != null) {
            const attPos = this.transform(attacker.x, attacker.y, w, h);
            if (!attPos.clipped) {
              ctx.strokeStyle = 'rgba(255, 175, 60, 0.75)';
              ctx.lineWidth = 1.3;
              ctx.setLineDash([3, 3]);
              ctx.beginPath();
              ctx.moveTo(s.x, s.y);
              ctx.lineTo(attPos.x, attPos.y);
              ctx.stroke();
              ctx.setLineDash([]);
            }
          }
        }
      }
    }

    // Render Players
    for (const p of this.frame.players || []) {
      if (p.x == null || p.y == null) continue;
      const pos = this.transform(p.x, p.y, w, h);
      if (pos.clipped) continue;

      const team = this.teamForPlayer(p.player_id);
      let color = team?.jersey_color || '#6bb9e7';
      const isSel = Number(p.player_id) === this.selectedId;
      const isDetected = p.is_detected !== false;
      const speed = Number(p.speed_mps);
      const isCarrier = possessionId != null && Number(p.player_id) === possessionId;
      const isPossessionTeam = possessionGroup && team?.side === possessionGroup;

      if (this.layer === 'speed') {
        color = speedColor(speed);
      } else if (this.layer === 'detection' && !isDetected) {
        color = '#8da0ad';
      }

      ctx.save();
      ctx.shadowColor = isSel || isCarrier ? '#42d5ff' : 'transparent';
      ctx.shadowBlur = isSel ? 18 : (isCarrier ? 12 : 0);

      if (this.layer === 'possession' && isPossessionTeam) {
        ctx.fillStyle = isCarrier ? 'rgba(240, 201, 74, 0.28)' : 'rgba(79, 209, 139, 0.14)';
        ctx.strokeStyle = isCarrier ? '#f0c94a' : 'rgba(79, 209, 139, 0.5)';
        ctx.lineWidth = isCarrier ? 2.2 : 1.0;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y + 3, isCarrier ? 22 : 16, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }

      // Ground shadow / marker
      ctx.fillStyle = rgba(color, isSel ? 0.35 : 0.22);
      ctx.strokeStyle = color;
      ctx.lineWidth = isSel ? 2.5 : 1.5;
      if (!isDetected) {
        ctx.setLineDash([3, 2]); // visually distinct outline for extrapolated positions
      }
      ctx.beginPath();
      ctx.ellipse(pos.x, pos.y + 8, isSel ? 18 : 13, isSel ? 7 : 5, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.setLineDash([]);

      // Stylized player body avatar
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(pos.x, pos.y - 5, isSel ? 6.5 : 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#eef7fb';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pos.x, pos.y);
      ctx.lineTo(pos.x, pos.y + 8);
      ctx.stroke();
      ctx.restore();

      if (this.layer === 'speed' && Number.isFinite(speed)) {
        const label = `${Math.round(speed * 3.6)}`;
        ctx.fillStyle = '#06141e';
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.font = '700 10px Segoe UI, system-ui, sans-serif';
        const tw = ctx.measureText(label).width;
        ctx.fillRect(pos.x - tw / 2 - 4, pos.y + 13, tw + 8, 14);
        ctx.strokeRect(pos.x - tw / 2 - 4, pos.y + 13, tw + 8, 14);
        ctx.fillStyle = '#ffffff';
        ctx.fillText(label, pos.x - tw / 2, pos.y + 24);
      } else if (this.layer === 'detection' && !isDetected) {
        ctx.fillStyle = 'rgba(6, 20, 30, 0.9)';
        ctx.strokeStyle = '#8da0ad';
        ctx.lineWidth = 1;
        ctx.font = '700 9px Segoe UI, system-ui, sans-serif';
        ctx.fillRect(pos.x - 12, pos.y + 13, 24, 13);
        ctx.strokeRect(pos.x - 12, pos.y + 13, 24, 13);
        ctx.fillStyle = '#d4e0e8';
        ctx.fillText('EXT', pos.x - 9, pos.y + 23);
      } else if (this.layer === 'possession' && isCarrier) {
        ctx.fillStyle = '#f0c94a';
        ctx.font = '800 10px Segoe UI, system-ui, sans-serif';
        ctx.fillText('BALL', pos.x - 12, pos.y + 24);
      }

      // Selected player floating badge
      if (isSel) {
        ctx.fillStyle = '#06141e';
        ctx.strokeStyle = '#56d5ff';
        ctx.lineWidth = 1.2;
        const pl = this.playerMap.get(Number(p.player_id));
        const label = playerName(pl) || String(p.player_id);
        ctx.font = '600 11px Segoe UI, system-ui, sans-serif';
        const tw = Math.min(ctx.measureText(label).width, Math.max(20, w - 28));
        const labelX = Math.max(7, Math.min(w - tw - 21, pos.x - tw / 2 - 7));
        ctx.fillRect(labelX, pos.y - 32, tw + 14, 20);
        ctx.strokeRect(labelX, pos.y - 32, tw + 14, 20);
        ctx.fillStyle = '#ffffff';
        ctx.fillText(label, labelX + 7, pos.y - 18, tw);
      }

      this.lastScreenPlayers.push({ playerId: Number(p.player_id), x: pos.x, y: pos.y });
    }

    // Render Ball
    if (ball && ball.x != null && ball.y != null) {
      const pos = this.transform(ball.x, ball.y, w, h);
      if (!pos.clipped) {
        const bz = Number(ball.z) || 0.0;
        if (bz > 0.15) {
          // Ball ground shadow when airborne
          ctx.fillStyle = 'rgba(0, 0, 0, 0.4)';
          ctx.beginPath();
          ctx.ellipse(pos.x, pos.y, 4.5, 2.5, 0, 0, Math.PI * 2);
          ctx.fill();
        }
        // Ball sphere
        const elevation = Math.min(25, bz * 6);
        ctx.fillStyle = '#ffffff';
        ctx.strokeStyle = '#08141d';
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y - elevation, 5.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }
    this.view = requestedView;
    if (requestedView !== '2d') {
      ctx.fillStyle = '#ffffff'; ctx.font = '12px Segoe UI';
      ctx.fillText('3D unavailable: 2D tracking', 12, 22);
    }
  }

  /** In 2D mode, selects the nearest drawn player within 26 px of the click via onSelect. */
  handleClick(e) {
    if (this.scene3d.active) return;
    const r = this.canvas.getBoundingClientRect();
    const x = e.clientX - r.left;
    const y = e.clientY - r.top;
    let best = null;
    let dist = 26;
    for (const p of this.lastScreenPlayers) {
      const d = Math.hypot(p.x - x, p.y - y);
      if (d < dist) {
        dist = d;
        best = p.playerId;
      }
    }
    if (best != null) this.onSelect?.(best);
  }
}

/**
 * Draws the tactical space proxy with complete regulation pitch markings.
 */
export function drawSpaceProxy(canvas, frame, meta) {
  const { ctx, width: w, height: h } = dprCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const L = Number(meta?.pitch_length) || 105.0;
  const W = Number(meta?.pitch_width) || 68.0;
  const pad = 12;
  const scale = Math.min((w - 2 * pad) / L, (h - 2 * pad) / W);
  const cx = w / 2;
  const cy = h / 2;
  /** Maps pitch metres to canvas CSS pixels around the canvas centre. */
  const proj = (x, y) => ({ x: cx + x * scale, y: cy + y * scale });

  // Pitch background
  ctx.fillStyle = '#0a2a1d';
  ctx.fillRect(0, 0, w, h);

  // Pitch boundary
  const pTL = proj(-L / 2, -W / 2);
  const pBR = proj(L / 2, W / 2);
  ctx.strokeStyle = 'rgba(230, 245, 237, 0.6)';
  ctx.lineWidth = 1;
  ctx.strokeRect(pTL.x, pTL.y, pBR.x - pTL.x, pBR.y - pTL.y);

  // Halfway line & center circle
  const pMidT = proj(0, -W / 2);
  const pMidB = proj(0, W / 2);
  ctx.beginPath();
  ctx.moveTo(pMidT.x, pMidT.y);
  ctx.lineTo(pMidB.x, pMidB.y);
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(cx, cy, 9.15 * scale, 0, Math.PI * 2);
  ctx.stroke();

  // Penalty areas
  const lBoxTL = proj(-L / 2, -20.16);
  const lBoxBR = proj(-L / 2 + 16.5, 20.16);
  ctx.strokeRect(lBoxTL.x, lBoxTL.y, lBoxBR.x - lBoxTL.x, lBoxBR.y - lBoxTL.y);

  const rBoxTL = proj(L / 2 - 16.5, -20.16);
  const rBoxBR = proj(L / 2, 20.16);
  ctx.strokeRect(rBoxTL.x, rBoxTL.y, rBoxBR.x - rBoxTL.x, rBoxBR.y - rBoxTL.y);

  if (!frame || !meta) return;

  const players = new Map((meta.players || []).map(p => [Number(p.player_id), p]));
  const teams = new Map((meta.teams || []).map(t => [Number(t.team_id), t]));

  // Draw team influence blobs
  for (const p of frame.players || []) {
    if (p.x == null || p.y == null) continue;
    const pl = players.get(Number(p.player_id));
    const team = pl ? teams.get(Number(pl.team_id)): null;
    const q = proj(p.x, p.y);
    const color = team?.jersey_color || '#68bdeb';

    const g = ctx.createRadialGradient(q.x, q.y, 0, q.x, q.y, 32);
    g.addColorStop(0, rgba(color, 0.40));
    g.addColorStop(1, rgba(color, 0));
    ctx.fillStyle = g;
    ctx.fillRect(q.x - 32, q.y - 32, 64, 64);

    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(q.x, q.y, 3.2, 0, Math.PI * 2);
    ctx.fill();
  }
}
