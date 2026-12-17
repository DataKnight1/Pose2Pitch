import {drawOrientation} from './pose.js';
import {createTwinPitch, TWIN_LAYERS} from './twin-pitch.js';
import {getJSON} from './api.js';
import {loadReason} from './body-load.js';
import {playerName} from './identity.js';
import {escapeHtml} from './workspace.js';

const finite = Number.isFinite;
const unavailable = 'Unavailable';
const LOAD = {elevated: '#ffd23f', high: '#ff5a47'};
/** Format a finite model output while keeping null distinct from zero. */
const value = (n, unit, decimals = 1) => finite(n) ? n.toFixed(decimals).replace(/^-(?=[0.]+$)/, '') + unit : unavailable;
/** Resolve the provider ID in this match only. */
const byId = (players, id) => id == null ? null : players?.find(p => Number(p.player_id) === Number(id));

// Widths are drawing weights. Every segment requires both 3D endpoints.
// The fourth value names the limb a body-load action can mark.
const links = [
  ['neck', 'nose', 5], ['neck', 'midHip', 6],
  ...['l', 'r'].flatMap(s => [
    ['neck', s+'Shoulder', 9], [s+'Shoulder', s+'Elbow', 7, s+'UpperArm'], [s+'Elbow', s+'Wrist', 5, s+'Forearm'],
    [s+'Wrist', s+'Thumb', 3], [s+'Wrist', s+'Pinky', 3], ['midHip', s+'Hip', 8],
    [s+'Hip', s+'Knee', 10, s+'Thigh'], [s+'Knee', s+'Ankle', 7, s+'Shank'], [s+'Ankle', s+'Heel', 5],
    [s+'Heel', s+'BigToe', 5], [s+'BigToe', s+'SmallToe', 3],
  ]),
];

/** Project actual joints into a rotatable anatomical inset without allocating another WebGL context. */
export function drawBody(canvas, joints, angle, color, load) {
  const c = canvas.getContext('2d');
  c.setTransform(2, 0, 0, 2, 0, 0);
  c.clearRect(0, 0, 120, 156);
  if (!joints) return;
  const yaw = angle * Math.PI / 180;
  const points = {};
  for (const [name, [x, y, z]] of Object.entries(joints)) {
    const depth = x * Math.sin(yaw) - y * Math.cos(yaw);
    points[name] = {x: x * Math.cos(yaw) + y * Math.sin(yaw), y: .16 * depth - .987 * z, depth};
  }
  const all = Object.values(points);
  if (!all.length) return;
  const xs = all.map(p => p.x), ys = all.map(p => p.y);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const scale = Math.min(98 / Math.max(1, Math.max(...xs) - Math.min(...xs)),
    129 / Math.max(1.7, Math.max(...ys) - Math.min(...ys)));
  for (const p of all) {
    p.x = 60 + scale * (p.x - cx);
    p.y = 76 + scale * (p.y - cy);
  }
  c.strokeStyle = '#f4f6ec40';
  c.lineWidth = 1;
  for (const rx of [33, 47]) {
    c.beginPath();
    c.ellipse(60, 142, rx, rx * .17, 0, 0, 2 * Math.PI);
    c.stroke();
  }
  // Paint from back to front so a side view preserves occlusion of the opposite limbs.
  const parts = links.filter(([a, b]) => points[a] && points[b])
    .map(([a, b, weight, limb]) => ({a: points[a], b: points[b], weight,
      tint: limb && load?.limbs.includes(limb) ? LOAD[load.level] : null}));
  const torso = ['lShoulder', 'rShoulder', 'rHip', 'lHip'].map(name => points[name]);
  if (torso.every(Boolean)) parts.push({a: torso[0], b: torso[2], torso});
  parts.sort((p, q) => p.a.depth + p.b.depth - q.a.depth - q.b.depth);
  c.lineCap = 'round';
  for (const {a, b, weight, torso, tint} of parts) {
    c.beginPath();
    c.moveTo(a.x, a.y);
    if (torso) {
      for (const p of torso) c.lineTo(p.x, p.y);
      c.closePath();
      c.fillStyle = color + '93';
      c.fill();
      c.lineWidth = 1;
      c.strokeStyle = color;
      c.stroke();
      continue;
    }
    c.lineTo(b.x, b.y);
    c.lineWidth = weight + (tint ? 3 : 0);
    c.strokeStyle = '#0c3427';
    c.stroke();
    c.lineWidth = weight + (tint ? 2 : -1);
    c.strokeStyle = tint || color + '99';
    c.stroke();
    c.lineWidth = 1;
    c.strokeStyle = tint || color;
    c.stroke();
  }
  for (const [name, p] of Object.entries(points)) {
    if (/Eye|Ear/.test(name)) continue;
    c.beginPath();
    c.arc(p.x, p.y, name === 'nose' ? 7 : /Knee|Elbow|Shoulder|Hip|Ankle/.test(name) ? 2.4 : 1, 0, 2 * Math.PI);
    c.fillStyle = name === 'nose' ? color : '#f4f6ec';
    c.fill();
  }
}

/** Present the existing one-second experimental scenario, with the XY comparator and model quality. */
function twinView({readiness, spatial, vision, tactical}, meta) {
  const cover = spatial.cover_point;
  const focus = playerName(byId(meta.players, tactical.target_player_id)) || unavailable;
  const band = readiness.quality?.contextual_sensitivity_band;
  const sensitivity = band?.length === 2 && band.every(finite) ? band.map(Math.round).join(' – ') : unavailable;
  const access = vision.ball?.p_visible;
  return `<p class="hud-model">Experimental, 1 s ahead. ${escapeHtml(readiness.metric_version)}</p>
    <dl class="hud-readout">
      <dt>Contextual readiness</dt><dd>${value(readiness.contextual_score, ' / 100', 0)}</dd>
      <dt>Sensitivity range</dt><dd>${sensitivity}</dd>
      <dt>Ball visibility proxy</dt><dd>${finite(access) ? value(access * 100, ' pts', 0) : unavailable}</dd>
      <dt>Cover time, tracking</dt><dd>${value(cover?.tracking_arrival_s, ' s', 2)}</dd>
      <dt>Cover time, with pose</dt><dd>${value(cover?.pose_arrival_s, ' s', 2)}</dd>
    </dl>
    <p class="hud-note">Cover target: ${escapeHtml(focus)}</p>`;
}

/** Render the snapshot without assigning a heading to an unresolved shoulder axis. */
function orientationView(host, result) {
  const {facing, context, drs} = result;
  const heading = finite(facing?.orientation_confidence) && !facing.is_ambiguous ? facing.facing_deg : null;
  const components = {positioning: 'Positioning', body_orientation: 'Orientation',
    stance: 'Stance', movement_readiness: 'Movement readiness'};
  host.innerHTML = `<canvas class="hud-compass" aria-label="Facing and direction to the ball and attacker"></canvas>
    <p class="hud-key"><span>Facing</span> · <span>Ball</span> · <span>Attacker</span></p>
    <dl class="hud-readout">
      <dt>Estimated facing</dt><dd>${finite(heading) ? value(heading, '°', 0) : 'Unresolved'}</dd>
      <dt>Agreement</dt><dd>${value(facing?.orientation_confidence, '%', 0)}</dd>
      <dt>Angle to ball</dt><dd>${value(finite(heading) ? context?.orientation_to_ball_deg : null, '°')}</dd>
      <dt>Distance to ball</dt><dd>${value(context?.distance_to_ball_m, ' m')}</dd>
      <dt>Pose offset</dt><dd>${value(result.pose_age_ms, ' ms', 0)}</dd></dl>
    <p class="hud-model">Experimental DRS · ${value(drs?.score, ' / 100', 0)}</p>
    <dl class="hud-readout">${Object.entries(components).map(([field, label]) =>
      `<dt>${label}</dt><dd>${value(drs?.components?.[field], '', 0)}</dd>`).join('')}</dl>
    <p class="hud-note">Experimental facing and readiness estimates. Missing components leave the score unavailable.</p>`;
  drawOrientation(host.querySelector('canvas'), {...facing, facing_deg: heading}, context);
}

/** Show every simulated ground pass from the focal position with the server's own feasibility flag. */
function passesView(result, meta) {
  const rows = [...result.options].sort((a, b) => (b.line_margin_s ?? -Infinity) - (a.line_margin_s ?? -Infinity))
    .map(option => {
      const name = playerName(byId(meta.players, option.receiver_id)) || String(option.receiver_id);
      const state = option.feasible == null ? 'Unknown' : option.feasible ? 'Yes' : 'No';
      return `<tr><th scope="row">${escapeHtml(name)}</th>
        <td>${value(option.line_margin_s, ' s', 2)}</td><td data-feasible="${state}">${state}</td></tr>`;
    });
  return `<p class="hud-model">Experimental. ${escapeHtml(result.model_versions.options)}</p>
    <p class="hud-note">Simulated pass from this player. Positive margin means the ball arrives first.</p>
    ${rows.length ? `<table aria-label="Ground pass scenarios"><thead><tr>
      <th>Receiver</th><th>Margin</th><th>Feasible</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
    : '<p>No tracked teammates.</p>'}`;
}

/** Bind the selected player to local playback. Expensive model queries run only on a frozen tracking frame. */
export function createArenaAnalysis(host, {onPause}) {
  host.innerHTML = `<section class="arena-hud" aria-label="Player analysis" hidden>
    <div class="hud-identity">
      <strong class="hud-number"></strong>
      <div><strong class="hud-name"></strong><span class="hud-detection"></span></div>
    </div>
    <div class="hud-modes" role="group" aria-label="Analysis layer">
      <button type="button" data-hud-mode="body">Body</button>
      <button type="button" data-hud-mode="orientation" title="Pause for facing and readiness">Orientation</button>
      <button type="button" data-hud-mode="twin" title="Pause and compare cover times">Twin</button>
      <button type="button" data-hud-mode="passes" title="Pause and simulate ground passes">Passes</button>
    </div>
    <div class="hud-body">
      <canvas width="240" height="312" role="slider" aria-label="Rotate pose" aria-valuemin="0"
        aria-valuemax="359" title="Drag or use the arrow keys to rotate"></canvas>
      <div class="hud-missing">Pose unavailable</div>
      <dl>
        <dt>Speed</dt><dd class="hud-speed"></dd>
        <dt>Trunk lean</dt><dd class="hud-lean"></dd>
        <dt>Body axis · ±180°</dt><dd class="hud-axis"></dd>
        <dt>Stance width</dt><dd class="hud-stance"></dd>
      </dl>
      <p class="hud-load" hidden></p>
      <div class="hud-quality"><span class="hud-alignment"></span><span class="hud-confidence"></span></div>
    </div>
    <div class="hud-results" tabindex="0" role="region" aria-label="Model results" aria-live="polite" hidden></div>
  </section>`;
  /** Scope every selector to this HUD, including isolated browser fixtures. */
  const el = selector => host.querySelector(selector);
  const root = el('.arena-hud'), body = el('.hud-body'), results = el('.hud-results'), canvas = el('canvas');
  const buttons = host.querySelectorAll('[data-hud-mode]');
  let context, key, poseTime, request, pending, drag, joints, color, load;
  let angle = 28, mode = 'body', miniPitch, layerKey = 'arrival_delta';

  /** Rotate only the reconstruction, preserving every source coordinate and measurement. */
  function rotate(degrees) {
    angle = (Math.round(degrees) % 360 + 360) % 360;
    canvas.setAttribute('aria-valuenow', String(angle));
    canvas.setAttribute('aria-valuetext', `${angle} degrees`);
    drawBody(canvas, joints, angle, color, load);
  }
  canvas.addEventListener('keydown', event => {
    const options = {ArrowLeft: angle - 15, ArrowRight: angle + 15, ArrowUp: angle + 15,
      ArrowDown: angle - 15, Home: 0, End: 359};
    if (!Object.hasOwn(options, event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    rotate(options[event.key]);
  });
  canvas.addEventListener('pointerdown', event => {
    canvas.setPointerCapture(event.pointerId);
    drag = {x: event.clientX, angle};
  });
  canvas.addEventListener('pointermove', event => {
    if (drag && canvas.hasPointerCapture(event.pointerId)) rotate(drag.angle + (event.clientX - drag.x) * 2);
  });
  canvas.addEventListener('lostpointercapture', () => { drag = null; });

  /** Keep derived measurements on the nearest native sample even if the body is a bounded display blend. */
  function renderBody(frame, player) {
    const sample = player && frame.poseBuffer?.at(player.player_id, frame.period,
      frame.pose_timestamp_ms ?? frame.timestamp_ms);
    joints = sample?.pose_status === 'missing' ? null : sample?.skeleton;
    const pose = joints ? sample.pose : null, confidence = pose?.pose_confidence;
    const low = finite(confidence) && confidence < 50;
    color = low ? '#c8b79c' : finite(confidence) ? '#dfe8da' : '#9eaaa8';
    canvas.hidden = !joints;
    el('.hud-missing').hidden = Boolean(joints);
    canvas.tabIndex = joints ? 0 : -1;
    rotate(angle);
    el('.hud-load').hidden = !load;
    el('.hud-load').dataset.level = load?.level || '';
    el('.hud-load').textContent = load ? `${load.label}. ${loadReason(load.action)}.` : '';
    el('.hud-speed').textContent = finite(player?.speed_mps) ? value(player.speed_mps * 3.6, ' km/h') : unavailable;
    el('.hud-lean').textContent = value(pose?.trunk_lean_deg, '°');
    el('.hud-axis').textContent = value(pose?.body_axis_deg, '°', 0);
    el('.hud-stance').textContent = value(pose?.stance_width_m, ' m', 2);
    const status = sample?.pose_status === 'nearest' ? 'Nearest' : 'Interpolated';
    el('.hud-alignment').textContent = !joints ? 'No pose sample'
      : sample.pose_status === 'measured'
        ? (window.posePackage?.demo ? 'Simulated pose, derived values' : 'Measured pose, derived values')
      : `${status} pose, angles and width ${Math.round(sample.pose_age_ms)} ms away`;
    el('.hud-confidence').style.color = color;
    el('.hud-confidence').textContent = !joints ? '' : `${low ? 'Low confidence' : 'Confidence'} `
      + `${value(confidence, '%', 0)}, mean p90 error ${value(pose?.avg_error_cm, ' cm')}`;
  }

  /** Discard superseded work even when a response is already queued. */
  function cancel() {
    clearTimeout(pending);
    request?.abort();
    miniPitch?.dispose();
    miniPitch = null;
  }

  /** Request one paused model output and verify the full key before attaching it to this player's HUD. */
  async function analyse({matchId, frame, playerId, meta}, layer) {
    const {period, timestamp_ms} = frame;
    const params = new URLSearchParams({period, timestamp_ms});
    const twin = layer === 'twin';
    if (twin) params.set('player_id', playerId);
    const orientation = layer === 'orientation';
    const endpoint = twin ? 'defensive-twin' : `players/${Number(playerId)}/${orientation ? 'snapshot' : 'options'}`;
    request = new AbortController();
    const {signal} = request;
    try {
      const result = await getJSON(`/api/matches/${Number(matchId)}/${endpoint}?${params}`, {signal});
      if (signal.aborted) return;
      if (orientation) {
        if (result.period !== period || result.timestamp_ms !== timestamp_ms || result.player?.player_id !== playerId) {
          results.textContent = 'No snapshot for this sample.';
          return;
        }
        return orientationView(results, result);
      }
      if (result.status !== 'available') {
        results.textContent = String(result.reason || unavailable).replaceAll('_', ' ');
        return;
      }
      if ((result.match?.match_id ?? result.match_id) !== Number(matchId) || result.period !== period
        || result.timestamp_ms !== timestamp_ms
        || (result.selected_player_id ?? result.player_id) !== Number(playerId)) {
        results.textContent = 'No model output for this sample.';
        return;
      }
      if (!twin) {
        results.innerHTML = passesView(result, meta);
        return;
      }
      results.innerHTML = `<label class="hud-layer">Defensive Twin<select aria-label="Twin map layer"></select></label>
        <canvas class="hud-map" tabindex="0" aria-label="Inspect the model grid with arrow keys"></canvas>
        <output class="hud-cell"></output>${twinView(result, meta)}`;
      const picker = el('.hud-layer select'), cell = el('.hud-cell');
      for (const id of ['arrival_delta', 'tracking', 'pose', 'control', 'vision', 'occlusion', 'uncertainty']) {
        picker.add(new Option(TWIN_LAYERS[id].label, id));
      }
      picker.value = layerKey;
      miniPitch = createTwinPitch(el('.hud-map'), {
        onSelect: id => context?.onSelect?.(id),
        onInspect: item => {
          if (!item?.xy) cell.textContent = cell.dataset.legend;
          else cell.textContent = item.actor ? item.label
            : `${item.xy.map(n => Math.round(n)).join(', ')} m · ${value(item.value, ' ' + item.unit, 2)}`;
        },
      });
      picker.onchange = () => {
        layerKey = picker.value;
        const info = TWIN_LAYERS[layerKey];
        cell.textContent = cell.dataset.legend = layerKey === 'arrival_delta' ? 'Blue −1 s · Coral +1 s · Pose minus tracking'
          : `${info.range.join(' to ')} ${info.unit} · Select a cell`;
        const mode = ['vision', 'occlusion'].includes(layerKey) ? 'vision' : 'space';
        miniPitch.render(result, {layer: layerKey, mode});
      };
      picker.onchange();
    } catch (error) {
      if (!signal.aborted) results.textContent = `Analysis unavailable. ${error.message}`;
    }
  }

  /** Refresh playback data, invalidate the previous model immediately on any selection change. */
  function update(next) {
    const {matchId, meta, frame, playerId, playing} = next;
    context = next;
    if (playing) mode = 'body';
    const stamp = mode === 'body' ? frame.pose_timestamp_ms ?? frame.timestamp_ms : frame.timestamp_ms;
    load = next.load;
    const selection = [mode, matchId, playerId, frame.period, frame.timestamp_ms, load?.label].join('/');
    if (key === selection && stamp === poseTime) return;
    poseTime = stamp;
    const info = byId(meta.players, playerId), point = byId(frame.players, playerId);
    const player = finite(point?.x) && finite(point?.y) ? point : null;
    if (key === selection) return renderBody(frame, player);
    key = selection;
    cancel();
    root.hidden = false;
    el('.hud-number').textContent = info?.number ?? '';
    el('.hud-name').textContent = playerName(info) || (playerId == null ? 'Select a player' : String(playerId));
    el('.hud-detection').textContent = !player ? 'Tracking unavailable' : player.is_detected == null
      ? 'Detection unknown' : player.is_detected ? 'XY detected' : 'XY extrapolated';
    for (const button of buttons) button.setAttribute('aria-pressed', String(mode === button.dataset.hudMode));
    body.hidden = mode !== 'body';
    results.hidden = !body.hidden;
    results.textContent = '';
    results.scrollTop = 0;
    if (!body.hidden) return renderBody(frame, player);
    if (!player || !finite(frame.period) || !finite(frame.timestamp_ms)) {
      results.textContent = 'No tracking sample for this selection.';
      return;
    }
    results.textContent = 'Analysing this frame…';
    pending = setTimeout(analyse, 120, next, mode);
  }
  for (const button of buttons) button.addEventListener('click', () => {
    if (!context) return;
    if (context.playing && button.dataset.hudMode !== 'body') onPause();
    mode = button.dataset.hudMode;
    key = null;
    if (context) update({...context, playing: mode === 'body' && context.playing});
  });

  /** Drop source references and queued model work before leaving the frame or switching matches. */
  function clear() {
    cancel();
    mode = 'body';
    root.hidden = true;
    context = key = joints = load = null;
    results.textContent = '';
  }
  return {update, clear, destroy() { clear(); root.remove(); }};
}
