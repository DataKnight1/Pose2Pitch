/* Canvas view of a single Defensive Twin snapshot and its supported model cells. */

const COLOUR = {
  ink: '#04180f', turf: '#0d3a2c', turfLight: '#114434', line: '#8faeaa',
  tracking: '#64d4ed', pose: '#c4b1fb', vision: '#71e2b3', threat: '#ffac90',
  coverage: '#ffd594', home: '#d8e6e9', away: '#eab9a4', empty: '#184a3b',
};

/** Fixed scales and readable labels for each analytical overlay. */
export const TWIN_LAYERS = Object.freeze({
  none: {label: 'Tracking positions', unit: '', range: null},
  position: {label: 'Position-only arrival', unit: 's', range: [0, 6]},
  velocity: {label: 'Velocity-conditioned arrival', unit: 's', range: [0, 6]},
  tracking: {label: 'Tracking arrival', unit: 's', range: [0, 6]},
  pose: {label: 'Pose-augmented arrival', unit: 's', range: [0, 6]},
  arrival_delta: {label: 'Pose − tracking arrival', unit: 's', range: [-1, 1]},
  tracking_control: {label: 'Tracking spatial influence', unit: 'score', range: [0, 1]},
  control: {label: 'Pose-augmented spatial influence', unit: 'score', range: [0, 1]},
  picd: {label: 'Pose − tracking control score', unit: 'score', range: [-0.5, 0.5]},
  vulnerability: {label: 'Defensive vulnerability', unit: 'score', range: [0, 1]},
  vision: {label: 'Estimated visual access', unit: 'score', range: [0, 1]},
  occlusion: {label: 'Estimated occlusion', unit: 'score', range: [0, 1]},
  blind_side: {label: 'Outside estimated field of view', unit: 'score', range: [0, 1]},
  adjusted: {label: 'Access-adjusted influence', unit: 'score', range: [0, 1]},
  uncertainty: {label: 'Heading sensitivity span', unit: 's', range: [0, 1]},
});

const VISION_LAYERS = ['vision', 'occlusion', 'blind_side', 'adjusted'];
const CONTROL_LAYERS = ['tracking_control', 'control', 'picd', 'vulnerability'];
const COLOUR_SCALE = {
  position: [148, 181, 185], velocity: [142, 194, 240], tracking: [76, 201, 240], pose: [195, 155, 255],
  tracking_control: [76, 201, 240], control: [195, 155, 255], vulnerability: [255, 152, 114],
  vision: [104, 232, 179], occlusion: [243, 163, 109], blind_side: [208, 134, 241], adjusted: [135, 222, 179],
  uncertainty: [244, 211, 136],
};

/** True for a finite two-coordinate pitch point. */
const validPoint = point => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite);

/** Map a bounded fraction to the unit interval. */
const clamp = value => Math.max(0, Math.min(1, value));

/** Keep metric geometry aligned with SkillCorner coordinates, with positive y up. */
function pitchTransform(width, height, length, breadth) {
  const pad = Math.max(12, Math.min(30, Math.min(width, height) * 0.061));
  const scale = Math.max(0.01, Math.min((width - 2 * pad) / length, (height - 2 * pad) / breadth));
  return {
    width, height, length, breadth, scale,
    screen: ([x, y]) => [width / 2 + x * scale, height / 2 - y * scale],
    metric: ([x, y]) => [(x - width / 2) / scale, (height / 2 - y) / scale],
  };
}

/** Resolve a typed visual layer and the parallel series used by its inspection readout. */
function analyticalLayer(frame, key, team) {
  const spatial = frame?.spatial || {};
  const visual = frame?.vision || {};
  const roster = frame?.actors || [];
  const focus = roster.find(actor => actor.player_id === frame?.selected_player_id);
  const teamMode = Boolean(team && team !== 'individual');
  const teamId = typeof team === 'number' ? team : focus?.team_id;
  const teamSpace = spatial.teams?.[teamId] || {};
  const personSpace = spatial.individual || {};
  const model = teamMode ? teamSpace : personSpace;
  const descriptor = TWIN_LAYERS[key] || TWIN_LAYERS.none;
  const layer = {key, ...descriptor, grid: [], values: [], tracking: [], pose: [], low: [], high: []};
  if (key === 'none') return layer;
  if (VISION_LAYERS.includes(key)) {
    layer.grid = visual.grid_xy || spatial.grid_xy || [];
    const keyed = {
      vision: (teamMode ? visual.team?.p_visible : visual.p_visible),
      occlusion: visual.occlusion_fraction,
      blind_side: visual.p_fov?.map(value => Number.isFinite(value) ? 1 - value : null),
      adjusted: visual.access_adjusted_influence,
    };
    layer.values = keyed[key] || [];
    return layer;
  }
  layer.grid = spatial.grid_xy || [];
  if (CONTROL_LAYERS.includes(key)) {
    const useTeam = teamMode || key === 'picd' || key === 'vulnerability';
    layer.tracking = (useTeam ? teamSpace.tracking_control_score : personSpace.tracking_influence) || [];
    layer.pose = (useTeam ? teamSpace.pose_control_score : personSpace.pose_influence) || [];
    const keyed = {
      tracking_control: layer.tracking,
      control: layer.pose,
      picd: teamSpace.picd_score,
      vulnerability: spatial.defensive_vulnerability_score,
    };
    layer.values = keyed[key] || [];
    if (!useTeam) layer.label += ' · selected player';
    return layer;
  }
  layer.tracking = model.tracking_arrival_s || [];
  layer.pose = model.pose_arrival_s || [];
  layer.low = teamMode ? [] : personSpace.heading_sensitivity_min_s || [];
  layer.high = teamMode ? [] : personSpace.heading_sensitivity_max_s || [];
  if (key === 'uncertainty') {
    layer.values = layer.high.map((high, i) => (
      Number.isFinite(high) && Number.isFinite(layer.low[i]) ? high - layer.low[i] : null
    ));
  } else {
    layer.values = (key === 'arrival_delta' ? model.arrival_difference_s : model[`${key}_arrival_s`]) || [];
  }
  return layer;
}

/** Map supported values to a sequential or zero-centred diverging colour scale. */
function heatColour(layer, value) {
  if (!Number.isFinite(value) || !layer.range) return null;
  const [low, high] = layer.range;
  if (low < 0) {
    const arrival = layer.key === 'arrival_delta';
    const positive = arrival ? [255, 161, 130] : [100, 215, 187];
    const negative = arrival ? [92, 206, 232] : [255, 161, 130];
    const strength = clamp(Math.abs(value) / (value >= 0 ? high : -low));
    const tone = value >= 0 ? positive : negative;
    return strength < 0.001 ? 'rgba(190, 213, 227, .065)' : `rgba(${tone.join(',')},${0.13 + strength * 0.69})`;
  }
  const intensity = clamp((value - low) / (high - low));
  const arrival = ['position', 'velocity', 'tracking', 'pose'].includes(layer.key);
  const strong = arrival ? 1 - intensity : intensity;
  return `rgba(${(COLOUR_SCALE[layer.key] || [165, 189, 213]).join(',')},${0.075 + strong * 0.73})`;
}

/** Stroke finite ordered points without bridging gaps in a boundary or trajectory. */
function path(context, view, points, {close = false, fill = false} = {}) {
  const present = points.filter(validPoint);
  if (present.length < 2) return;
  context.beginPath();
  let continued = false;
  for (const point of points) {
    if (!validPoint(point)) {
      continued = false;
      continue;
    }
    const [x, y] = view.screen(point);
    if (continued) context.lineTo(x, y);
    else context.moveTo(x, y);
    continued = true;
  }
  if (close && present.length === points.length) {
    context.closePath();
    if (fill) context.fill();
  }
  context.stroke();
}

/** Stroke a pitch rectangle specified in metres. */
function fieldRect(context, view, x, y, width, height) {
  const [left, top] = view.screen([x, y + height]);
  context.strokeRect(left, top, width * view.scale, height * view.scale);
}

/** Stroke a regulation-radius centre circle or arc. */
function fieldArc(context, view, point, metres, start = 0, end = Math.PI * 2) {
  const [x, y] = view.screen(point);
  context.beginPath();
  context.arc(x, y, metres * view.scale, start, end);
  context.stroke();
}

/** Paint the pitch surface and restrained mowing bands, leaving space for goals. */
function ground(context, view) {
  const [left, top] = view.screen([-view.length / 2, view.breadth / 2]);
  const width = view.length * view.scale, height = view.breadth * view.scale;
  context.fillStyle = COLOUR.ink;
  context.fillRect(0, 0, view.width, view.height);
  const gradient = context.createLinearGradient(left, top, left + width, top + height);
  gradient.addColorStop(0, COLOUR.turfLight);
  gradient.addColorStop(1, COLOUR.turf);
  context.fillStyle = gradient;
  context.fillRect(left, top, width, height);
  context.fillStyle = 'rgba(181, 238, 214, .03)';
  for (let band = 0; band < 12; band += 2) context.fillRect(left + band * width / 12, top, width / 12, height);
}

/** Paint full field markings above the analytical colours. */
function markings(context, view) {
  const L = view.length / 2, W = view.breadth / 2;
  context.save();
  context.strokeStyle = COLOUR.line;
  context.globalAlpha = 0.76;
  context.lineWidth = 0.9;
  fieldRect(context, view, -L, -W, 2 * L, 2 * W);
  path(context, view, [[0, -W], [0, W]]);
  fieldArc(context, view, [0, 0], 9.15);
  for (const sign of [-1, 1]) {
    const x = sign * L;
    fieldRect(context, view, Math.min(x, x - sign * 16.5), -20.16, 16.5, 40.32);
    fieldRect(context, view, Math.min(x, x - sign * 5.5), -9.16, 5.5, 18.32);
    fieldRect(context, view, Math.min(x, x + sign * 2.0), -3.66, 2.0, 7.32);
    const centre = sign < 0 ? 0 : Math.PI;
    const angle = Math.acos(5.5 / 9.15);
    fieldArc(context, view, [x - sign * 11, 0], 9.15, centre - angle, centre + angle);
  }
  context.fillStyle = COLOUR.line;
  for (const point of [[0, 0], [-L + 11, 0], [L - 11, 0]]) {
    const [x, y] = view.screen(point);
    context.beginPath();
    context.arc(x, y, 1.65, 0, Math.PI * 2);
    context.fill();
  }
  context.restore();
}

/** Draw exact sampled cells, keeping unsupported comparisons visibly separate. */
function heatmap(context, view, layer, metres, alpha) {
  if (!(metres > 0) || !layer.range || !layer.grid.length) return;
  const [left, top] = view.screen([-view.length / 2, view.breadth / 2]);
  const size = metres * view.scale;
  context.save();
  context.beginPath();
  context.rect(left, top, view.length * view.scale, view.breadth * view.scale);
  context.clip();
  context.globalAlpha = alpha;
  for (let i = 0; i < layer.grid.length; i++) {
    const [x, y] = view.screen(layer.grid[i]);
    const colour = heatColour(layer, layer.values[i]);
    if (colour) {
      context.fillStyle = colour;
      context.fillRect(x - size / 2, y - size / 2, size + 0.2, size + 0.2);
    } else if (size >= 4) {
      context.fillStyle = 'rgba(181, 209, 224, .035)';
      context.fillRect(x - size / 2, y - size / 2, size, size);
      context.strokeStyle = 'rgba(181, 209, 224, .13)';
      context.lineWidth = 0.65;
      context.beginPath();
      context.moveTo(x - size * 0.24, y + size * 0.24);
      context.lineTo(x + size * 0.24, y - size * 0.24);
      context.stroke();
    }
  }
  context.restore();
}

/** Draw a tapered heading, translation or movement arrow in metric coordinates. */
function arrow(context, view, from, to, colour, {dash = [], width = 1.5} = {}) {
  if (!validPoint(from) || !validPoint(to)) return;
  const [x, y] = view.screen(from), [ex, ey] = view.screen(to);
  if (Math.hypot(ex - x, ey - y) < 3) return;
  const angle = Math.atan2(ey - y, ex - x);
  context.save();
  context.strokeStyle = colour;
  context.lineWidth = width;
  context.setLineDash(dash);
  path(context, view, [from, to]);
  context.setLineDash([]);
  context.beginPath();
  context.moveTo(ex - 6 * Math.cos(angle - 0.52), ey - 6 * Math.sin(angle - 0.52));
  context.lineTo(ex, ey);
  context.lineTo(ex - 6 * Math.cos(angle + 0.52), ey - 6 * Math.sin(angle + 0.52));
  context.stroke();
  context.restore();
}

/** Convert a pitch bearing and metric magnitude to an arrow endpoint. */
function direction(origin, degrees, distance) {
  if (!validPoint(origin) || !Number.isFinite(degrees)) return null;
  const radians = degrees * Math.PI / 180;
  return [origin[0] + distance * Math.cos(radians), origin[1] + distance * Math.sin(radians)];
}

/** Mark an in-play reference point or model comparison endpoint. */
function diamond(context, view, point, colour, radius, fill = false) {
  if (!validPoint(point)) return;
  const [x, y] = view.screen(point);
  context.save();
  context.beginPath();
  context.moveTo(x, y - radius);
  context.lineTo(x + radius, y);
  context.lineTo(x, y + radius);
  context.lineTo(x - radius, y);
  context.closePath();
  context.lineWidth = 1.35;
  context.strokeStyle = colour;
  context.fillStyle = fill ? colour : COLOUR.ink;
  context.fill();
  context.stroke();
  context.restore();
}

/** Draw player-specific or collective tactical references appropriate to the active mode. */
function contextOverlays(context, view, frame, mode) {
  const spatial = frame?.spatial || {};
  const tactical = frame?.tactical || {};
  const actors = frame?.actors || [];
  const actor = actors.find(player => player.player_id === frame?.selected_player_id);
  if (!actor) return;
  const spatialMode = mode === 'space' || mode === 'spatial';
  const visionMode = mode === 'vision' || mode === 'visual';
  const teamMode = mode === 'team' || mode === 'tactical' || mode === 'interaction';
  context.save();
  if (spatialMode || teamMode) {
    const lane = spatial.lane || {};
    context.lineWidth = 1.2;
    context.setLineDash([6, 5]);
    context.strokeStyle = COLOUR.coverage;
    path(context, view, lane.grid_xy || []);
    if (spatialMode) {
      for (const [layer, colour] of [['tracking', COLOUR.tracking], ['pose', COLOUR.pose]]) {
        context.lineWidth = 1.65;
        context.strokeStyle = colour;
        context.setLineDash(layer === 'tracking' ? [4, 4] : []);
        context.fillStyle = layer === 'tracking' ? 'rgba(76,201,240,.12)' : 'rgba(195,155,255,.16)';
        const boundary = spatial.boundaries?.[`${layer}_boundary_xy`] || [];
        path(context, view, boundary, {close: true, fill: true});
      }
    }
    diamond(context, view, lane.tracking_first_intercept_xy, COLOUR.tracking, 4, true);
    diamond(context, view, lane.pose_first_intercept_xy, COLOUR.pose, 5);
    diamond(context, view, spatial.cover_point?.xy || tactical.cover_point_xy, COLOUR.coverage, 5.5);
  }
  if (teamMode) {
    const positions = new Map(actors.map(player => [player.player_id, player.xy]));
    const line = tactical.team_shape?.deep_line_player_ids || [];
    context.strokeStyle = COLOUR.tracking;
    context.lineWidth = 2.0;
    context.setLineDash([4, 5]);
    path(context, view, line.map(playerId => positions.get(playerId)));
    context.strokeStyle = 'rgba(135, 206, 217, .50)';
    context.lineWidth = 1;
    for (const support of tactical.support || []) path(context, view, [actor.xy, positions.get(support.player_id)]);
  }
  if (visionMode) {
    const target = frame.vision?.targets?.find(entry => entry.player_id === tactical.target_player_id);
    if (target?.status === 'available' && target.occlusion_fraction > 0.25) {
      context.strokeStyle = COLOUR.threat;
      context.lineWidth = 1.5;
      context.setLineDash([4, 4]);
      path(context, view, [actor.xy, target.xy]);
    }
    for (const blockerId of target?.blocker_player_ids || []) {
      const blocking = actors.find(candidate => candidate.player_id === blockerId);
      diamond(context, view, blocking?.xy, COLOUR.threat, 8);
    }
    arrow(context, view, actor.xy, direction(actor.xy, frame.vision?.head?.head_deg, 7.0), COLOUR.vision);
  }
  if (!teamMode) {
    arrow(context, view, actor.xy, direction(actor.xy, frame.vision?.torso_deg, 5.0), COLOUR.pose);
  }
  if (spatialMode) {
    const forecast = spatial.constant_velocity_endpoint_xy, observed = frame.observed_movement?.xy;
    arrow(context, view, actor.xy, forecast, COLOUR.tracking, {dash: [3, 3]});
    arrow(context, view, actor.xy, observed, COLOUR.home);
    diamond(context, view, forecast, COLOUR.tracking, 3);
    diamond(context, view, observed, COLOUR.home, 3, true);
  }
  context.restore();
}

/** Draw source positions with distinct focus, threat and extrapolation markers. */
function playerMarks(context, view, frame, focusId) {
  const chosen = frame?.selected_player_id;
  const target = frame?.tactical?.target_player_id;
  const players = (frame?.actors || []).filter(actor => validPoint(actor.xy));
  players.sort((first, second) => Number(first.player_id === chosen) - Number(second.player_id === chosen));
  const mobile = view.width < 525;
  context.save();
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.font = `600 ${mobile ? 8 : 10}px Archivo, system-ui, sans-serif`;
  const hits = [];
  for (const player of players) {
    const [x, y] = view.screen(player.xy);
    const selected = player.player_id === chosen;
    const threat = player.player_id === target;
    const keyboardFocus = player.player_id === focusId;
    const isHome = player.side === 'home' || player.team_id === frame.match?.home_team_id;
    const colour = selected ? COLOUR.pose : threat ? COLOUR.threat : isHome ? COLOUR.home : COLOUR.away;
    const radius = selected ? 9.0 : mobile ? 5.25 : 6.75;
    context.globalAlpha = player.detected ? 1.0 : 0.58;
    if (selected || threat || keyboardFocus) {
      context.beginPath();
      context.arc(x, y, radius + 4, 0, Math.PI * 2);
      context.lineWidth = selected || keyboardFocus ? 1.35 : 1;
      context.strokeStyle = keyboardFocus ? COLOUR.coverage : colour;
      context.setLineDash(threat ? [2, 3] : []);
      context.stroke();
    }
    context.beginPath();
    context.arc(x, y, radius, 0, Math.PI * 2);
    context.lineWidth = selected ? 1.9 : 1.0;
    context.setLineDash(player.detected ? [] : [2, 2]);
    context.fillStyle = selected ? colour : COLOUR.ink;
    context.strokeStyle = colour;
    context.fill();
    context.stroke();
    if (player.number != null) {
      context.fillStyle = selected ? COLOUR.ink : colour;
      context.fillText(String(player.number), x, y + 0.4);
    }
    hits.push({x, y, radius: radius + 6, player});
  }
  context.restore();
  const ball = frame?.ball;
  if (validPoint(ball?.xy)) {
    const [x, y] = view.screen(ball.xy);
    context.save();
    context.globalAlpha = ball.detected ? 1.0 : 0.48;
    context.beginPath();
    context.arc(x, y, 3.2, 0, Math.PI * 2);
    context.fillStyle = COLOUR.home;
    context.fill();
    context.lineWidth = 1.5;
    context.strokeStyle = COLOUR.ink;
    context.stroke();
    context.restore();
  }
  return hits;
}

/** Find the cell nearest the metric point without reporting a cell beyond its footprint. */
function nearestCell(grid, [x, y], limit = Infinity) {
  let best = -1, distance = limit ** 2;
  for (let i = 0; i < grid.length; i++) {
    const [px, py] = grid[i];
    const next = (px - x) ** 2 + (py - y) ** 2;
    if (next >= distance) continue;
    distance = next;
    best = i;
  }
  return best;
}

/** Draw a high-contrast inspection cursor without changing the model layer. */
function cursor(context, view, point, metres) {
  if (!validPoint(point)) return;
  const [x, y] = view.screen(point);
  const radius = Math.max(4, metres * view.scale / 2);
  context.save();
  context.lineWidth = 3;
  context.strokeStyle = COLOUR.ink;
  context.strokeRect(x - radius, y - radius, radius * 2, radius * 2);
  context.lineWidth = 1.15;
  context.strokeStyle = COLOUR.home;
  context.strokeRect(x - radius, y - radius, radius * 2, radius * 2);
  context.restore();
}

/** Wire mouse, touch and keyboard inspection for the independently sized tactical canvas. */
export function createTwinPitch(canvas, {onInspect, onSelect} = {}) {
  const context = canvas?.getContext('2d');
  if (!context) return {render() {}, clear() {}, dispose() {}};
  const initialTabIndex = canvas.getAttribute('tabindex');
  if (canvas.tabIndex < 0) canvas.tabIndex = 0;
  let frame = null, view = null, layer = analyticalLayer(null, 'none');
  let options = {}, hits = [], inspected = -1, playerFocus = -1, pinned = false;
  let request = 0, revealStart = 0, lastCell = null;
  const arrows = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1]};

  /** Queue a canvas update after layout rather than drawing per pointer event. */
  function schedule() {
    if (!request) request = requestAnimationFrame(draw);
  }

  /** Resize the backing store and paint the active snapshot. */
  function draw(now) {
    request = 0;
    const {width, height} = canvas.getBoundingClientRect();
    if (width < 2 || height < 2) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const pixelsWide = Math.round(width * dpr), pixelsHigh = Math.round(height * dpr);
    if (canvas.width !== pixelsWide) canvas.width = pixelsWide;
    if (canvas.height !== pixelsHigh) canvas.height = pixelsHigh;
    context.setTransform(dpr, 0, 0, dpr, 0, 0);
    view = pitchTransform(width, height, frame?.match?.pitch_length_m || 105, frame?.match?.pitch_width_m || 68);
    const opacity = revealStart ? 0.55 + clamp((now - revealStart) / 170) * 0.45 : 1;
    ground(context, view);
    heatmap(context, view, layer, frame?.spatial?.cell_m || 3, opacity);
    markings(context, view);
    if (options.bounds?.length === 4) {
      const [x0, y0, x1, y1] = options.bounds;
      const [left, top] = view.screen([x0, y1]), [right, bottom] = view.screen([x1, y0]);
      context.save();
      context.setLineDash([6, 4]);
      context.lineWidth = 1.4;
      context.strokeStyle = COLOUR.coverage;
      context.strokeRect(left, top, right - left, bottom - top);
      context.restore();
    }
    contextOverlays(context, view, frame, options.mode);
    hits = playerMarks(context, view, frame, frame?.actors?.[playerFocus]?.player_id);
    cursor(context, view, layer.grid[inspected], frame?.spatial?.cell_m || 3);
    if (opacity < 1) schedule();
    else revealStart = 0;
  }

  /** Emit raw values and comparison inputs for the selected analytical cell. */
  function inspect(index, input) {
    inspected = index;
    playerFocus = -1;
    lastCell = layer.grid[index] || null;
    if (!lastCell) onInspect?.(null);
    else {
      onInspect?.({
        xy: lastCell, x: lastCell[0], y: lastCell[1], value: layer.values[index] ?? null,
        tracking: layer.tracking[index] ?? null, pose: layer.pose[index] ?? null,
        low: layer.low[index] ?? null, high: layer.high[index] ?? null,
        label: layer.label, unit: layer.unit, range: layer.range, layer: layer.key, input,
      });
    }
    schedule();
  }

  /** Convert a pointer event into a local CSS-pixel point. */
  function localPoint(event) {
    const bounds = canvas.getBoundingClientRect();
    return [event.clientX - bounds.left, event.clientY - bounds.top];
  }

  /** Find the closest drawn player that intersects a pointer's target radius. */
  function hitPlayer([x, y]) {
    let best = null, distance = Infinity;
    for (const hit of hits) {
      const next = Math.hypot(x - hit.x, y - hit.y);
      if (next <= hit.radius && next <= distance) { best = hit.player; distance = next; }
    }
    return best;
  }

  /** Update the transient hover and cursor style. */
  function move(event) {
    if (!view || event.pointerType === 'touch') return;
    const local = localPoint(event);
    const player = hitPlayer(local);
    const index = nearestCell(layer.grid, view.metric(local), (frame?.spatial?.cell_m || 3) / Math.SQRT2);
    canvas.style.cursor = player ? 'pointer' : index >= 0 ? 'crosshair' : '';
    if (!pinned && index !== inspected) inspect(index, 'pointer');
  }

  /** Clear unpinned hover when leaving the pitch. */
  function leave() {
    if (!pinned && inspected !== -1) inspect(-1, 'pointer');
    canvas.style.cursor = '';
  }

  /** Select a player, or pin the chosen analytical cell through the next pointer movement. */
  function click(event) {
    if (!view) return;
    const local = localPoint(event);
    const player = hitPlayer(local);
    if (player) {
      onSelect?.(player.player_id);
      return;
    }
    const index = nearestCell(layer.grid, view.metric(local), (frame?.spatial?.cell_m || 3) / Math.SQRT2);
    pinned = index >= 0 && (!pinned || inspected !== index);
    inspect(pinned ? index : -1, 'pointer');
  }

  /** Inspect cells with arrows, cycle players with brackets and activate with Enter. */
  function keydown(event) {
    if (event.key === 'Escape') {
      event.stopPropagation();
      pinned = false;
      inspect(-1, 'keyboard');
      return;
    }
    const roster = frame?.actors || [];
    if ((event.key === '[' || event.key === ']') && roster.length) {
      event.preventDefault();
      event.stopPropagation();
      const step = event.key === '[' ? -1 : 1;
      const start = playerFocus >= 0 ? playerFocus : roster.findIndex(p => p.player_id === frame.selected_player_id);
      playerFocus = (start + step + roster.length) % roster.length;
      const actor = roster[playerFocus];
      onInspect?.({xy: actor.xy, label: actor.name || String(actor.player_id), actor, input: 'keyboard', unit: ''});
      inspected = -1;
      schedule();
      return;
    }
    if (event.key === 'Enter' && playerFocus >= 0) {
      event.preventDefault();
      event.stopPropagation();
      onSelect?.(roster[playerFocus]?.player_id);
      return;
    }
    if (!arrows[event.key] || !layer.grid.length) return;
    event.preventDefault();
    event.stopPropagation();
    const [dx, dy] = arrows[event.key], metres = frame?.spatial?.cell_m || 3;
    const point = layer.grid[inspected];
    const origin = point || roster.find(p => p.player_id === frame.selected_player_id)?.xy || [0, 0];
    const next = point ? [origin[0] + dx * metres, origin[1] + dy * metres] : origin;
    pinned = true;
    inspect(nearestCell(layer.grid, next), 'keyboard');
  }

  canvas.addEventListener('pointermove', move);
  canvas.addEventListener('pointerleave', leave);
  canvas.addEventListener('click', click);
  canvas.addEventListener('keydown', keydown);
  const resize = typeof ResizeObserver === 'function' ? new ResizeObserver(schedule) : null;
  resize?.observe(canvas);
  if (!resize) window.addEventListener('resize', schedule);

  return {
    /** Display one analytical snapshot and keep pinned metric coordinates across layer changes. */
    render(nextFrame, nextOptions = {}) {
      const nextKey = nextOptions.layer || 'none';
      const motion = document.documentElement.dataset.motion;
      const reduced = motion === 'reduced' || (motion !== 'full' && matchMedia('(prefers-reduced-motion: reduce)').matches);
      if (!reduced && nextKey !== layer.key) revealStart = performance.now();
      frame = nextFrame;
      options = nextOptions;
      layer = analyticalLayer(frame, nextKey, nextOptions.team);
      if (pinned && lastCell && layer.grid.length) inspect(nearestCell(layer.grid, lastCell), 'refresh');
      else if (inspected !== -1) inspect(-1, 'refresh');
      schedule();
    },
    /** Remove the inspected cell and any previously rendered match context. */
    clear() {
      frame = null;
      layer = analyticalLayer(null, 'none');
      hits = [];
      pinned = false;
      inspect(-1, 'refresh');
    },
    /** Detach events and release any scheduled canvas work. */
    dispose() {
      if (request) cancelAnimationFrame(request);
      request = 0;
      resize?.disconnect();
      if (!resize) window.removeEventListener('resize', schedule);
      canvas.removeEventListener('pointermove', move);
      canvas.removeEventListener('pointerleave', leave);
      canvas.removeEventListener('click', click);
      canvas.removeEventListener('keydown', keydown);
      if (initialTabIndex === null) canvas.removeAttribute('tabindex');
      else canvas.setAttribute('tabindex', initialTabIndex);
    },
  };
}
