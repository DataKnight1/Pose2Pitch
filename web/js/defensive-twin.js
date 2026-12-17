/* Defensive Twin workspace and an aligned Data Explorer for both SkillCorner matches. */
import {api, getJSON} from './api.js';
import {arenaHash, labHash, studioHash, twinHash} from './router.js';
import {clockLabel} from './studio.js';
import {createTwinPitch, TWIN_LAYERS} from './twin-pitch.js';
import {escapeHtml} from './workspace.js';

/** Workspace element by its stable identifier. */
const $ = id => document.getElementById(id);
const HORIZONS = [300, 500, 1000, 1500, 2000];
const PAGE = 18;
const MODES = {
  space: ['arrival_delta', 'tracking', 'pose', 'position', 'velocity', 'tracking_control', 'control',
    'picd', 'uncertainty', 'none'],
  vision: ['vision', 'occlusion', 'blind_side', 'adjusted', 'none'],
  team: ['picd', 'vulnerability', 'tracking_control', 'control', 'arrival_delta', 'none'],
  anatomy: ['none'],
  data: ['none'],
};
const FORMATS = {
  left_knee_flexion_deg: 'Left knee flexion', right_knee_flexion_deg: 'Right knee flexion',
  mean_knee_flexion_deg: 'Mean knee flexion', stance_width_norm: 'Stance width / leg length',
  pelvis_height_m: 'Pelvis to ankles', pelvis_lowering_norm: 'Relative pelvis lowering',
  trunk_lean_deg: 'Trunk inclination', shoulder_hip_separation_deg: 'Hip–shoulder separation',
};

/** Human-readable name for a versioned snake_case field. */
const words = key => String(key || '').replaceAll('_', ' ');
/** Fixed-point value with a distinct missing state and units. */
const number = (value, units = '', decimals = 2) => Number.isFinite(value)
  ? `${value.toFixed(decimals)}${units}` : 'Unavailable';
/** Model score shares display in score points on a 0–100 scale. */
const points = value => number(Number.isFinite(value) ? value * 100 : null, ' pts', 1);
/** Display label for a known player or unavailable selection. */
const actor = (frame, id) => frame?.actors?.find(candidate => candidate.player_id === id);
/** An option keeps all labels escaped and IDs as opaque strings. */
const option = (value, label) => `<option value="${escapeHtml(String(value))}">${escapeHtml(String(label))}</option>`;
/** A selected value read from a native menu with explicit null handling. */
const selectedNumber = select => select.value === '' ? null : Number(select.value);
/** Shorthand for a semantic label/value row. */
const labelValue = (label, value) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(String(value))}</dd></div>`;
/** Match-clock label paired with the explicit period. */
const matchTime = (time, period) => `${clockLabel(time)} · P${period}`;

/** Anatomy needs the measured skeleton and the contextual score shown beside it. */
const hasAnatomy = sample => sample?.pose?.status === 'available' && Number.isFinite(sample.readiness?.contextual_score);

/** Translate a provider episode into a synchronized match selection. */
function episodeSelection(row) {
  const attack = row.event_type === 'off_ball_run';
  return {period: row.period, t: row.timestamp_ms, player: attack ? null : row.player_id,
    target: attack ? row.player_id : row.carrier_id, from: row.event_type === 'on_ball_engagement' ? row.event_id : null};
}

const RUNS = {
  run_ahead_of_the_ball: 'moves ahead of the ball', behind: 'runs behind the back line',
  coming_short: 'comes short to offer a pass', dropping_off: 'drops away from the front line',
  overlap: 'overlaps on the outside', underlap: 'makes an inside run past the ball carrier',
  pulling_wide: 'pulls wide', pulling_half_space: 'moves into the channel between centre and wing',
  support: 'makes a supporting run', cross_receiver: 'moves into position for a cross',
};

/** Name the recorded action independently of what the model estimates at the selected instant. */
function actionLine(row) {
  const who = row.player || 'An opponent';
  if (row.event_type === 'off_ball_run') {
    const run = RUNS[row.event_subtype] || 'runs off the ball';
    return row.carrier ? `${row.carrier} in possession · ${who} ${run}.` : `${who} ${run}.`;
  }
  if (row.event_type === 'defensive_phase') return `Defensive unit · ${words(row.event_subtype)}`;
  return `${row.player || 'The defender'} engages ${row.carrier || 'the ball carrier'}.`;
}

/** Give coaches a reading of the current selection and a question to test against the replay. */
function coachingNote(frame, mode, action, layer, team) {
  const defender = actor(frame, frame.selected_player_id)?.name || 'the defender';
  const focus = actor(frame, frame.tactical.target_player_id)?.name || 'the opponent';
  const lead = action ? actionLine(action) : `${defender} · ${focus}`;
  const delta = frame.spatial.cover_point?.arrival_difference_s;
  const offset = Number.isFinite(delta) ? Math.abs(delta).toFixed(2) : null;
  let question = `Can ${defender} get goal-side of ${focus}?`;
  let detail = offset == null ? 'A pose comparison is unavailable here. Follow the run against the tracking positions.'
    : Math.abs(delta) < .005 ? 'Body orientation makes little difference to the estimated arrival at the cover point.'
      : `With body orientation, the model puts ${defender} ${offset} s ${delta > 0 ? 'later' : 'earlier'} at cover.`;
  if (mode === 'vision') {
    question = `Could ${team ? 'the unit' : defender} keep both the ball and ${focus} in view?`;
    detail = ({
      occlusion: 'Higher scores mark places where another player may block the view.',
      blind_side: 'Higher scores mark space outside the estimated field of view.',
      adjusted: 'Compare the space defenders could reach with the space they may also have in view.',
      none: 'Compare the positions of the ball and the runner before the next pass.',
    })[layer] || 'Brighter squares suggest better visual access. Look for a runner moving out of that area.';
    detail += ' Head direction cannot verify gaze or a successful scan.';
  } else if (mode === 'team') {
    const support = actor(frame, frame.tactical.support[0]?.player_id)?.name;
    question = `Who covers if ${defender} steps out?`;
    detail = (support ? `${support} is the closest tracked support. ` : '')
      + 'Check the gaps along the deepest line. Width is the spread across the pitch, depth is front to back.';
    if (layer === 'picd') detail += ' Positive values mean more modelled control with posture included.';
  } else if (mode === 'anatomy') {
    question = `How is ${defender} set to turn?`;
    detail = 'Rotate the pose and compare the hips, shoulders and feet. Check uncertainty before judging the stance.';
  } else if (layer === 'arrival_delta') {
    detail += ' Positive cells mean a later arrival. Use Visual access to check the sight line to the runner.';
  }
  return `<div><span>${escapeHtml(lead)}</span><h2>${escapeHtml(question)}</h2></div><p>${escapeHtml(detail)}</p>`;
}

/** Prefer the requested period and player before comparing distance to the requested sample. */
function nearestAnatomy(rows, {period, player, t}) {
  const inPeriod = rows.filter(row => row.period === period);
  const candidates = inPeriod.length ? inPeriod : rows;
  const forPlayer = candidates.filter(row => row.player_id === player);
  return (forPlayer.length ? forPlayer : candidates).reduce((nearest, row) =>
    !nearest || Math.abs(row.timestamp_ms - t) < Math.abs(nearest.timestamp_ms - t) ? row : nearest, null);
}

/** Versioned feature table with values and per-feature source dependencies. */
function featuresTable(profile, all = false) {
  const features = profile?.features || {};
  const names = all ? Object.keys(features) : Object.keys(FORMATS);
  const rows = names.map(name => {
    const units = name.endsWith('_deg') ? '°' : name.endsWith('_m') ? ' m' : '';
    const quality = profile?.quality?.[name];
    const info = quality?.status === 'available' ? number(quality.max_joint_error_cm, ' cm', 1)
      : (quality?.reasons || []).map(words).join(' · ') || 'Unavailable';
    const radius = quality?.sensitivity;
    return `<tr><th scope="row">${escapeHtml(FORMATS[name] || words(name))}</th>
      <td>${number(features[name], units)}</td><td>${escapeHtml(info)}</td>
      ${all ? `<td>${number(radius, units)}</td><td>${escapeHtml(quality?.source_joints?.join(', ') || '—')}</td>` : ''}
      </tr>`;
  }).join('');
  const extra = all ? '<th>Sensitivity</th><th>Source joints</th>' : '';
  return `<div class="twin-table-wrap"><table class="twin-table"><thead><tr>
    <th>Feature</th><th>Value</th><th>Max joint p90 / gate</th>${extra}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

/** Show measured joint coordinates, the uncertainty estimate and the acceptance gate. */
function jointTable(pose) {
  const rows = Object.entries(pose?.joints || {}).map(([joint, xyz]) => {
    const quality = pose.profile?.joint_quality?.[joint];
    return `<tr><th scope="row">${escapeHtml(joint)}</th>
      ${xyz.map(value => `<td>${number(value, ' m', 3)}</td>`).join('')}
      <td>${number(quality?.p90_mae_cm, ' cm', 1)}</td><td>${escapeHtml(words(quality?.status))}</td></tr>`;
  }).join('');
  if (!rows) return '<p>No measured joints at this sample.</p>';
  return `<div class="twin-table-wrap"><table class="twin-table"><thead><tr>
    <th>Joint</th><th>X</th><th>Y</th><th>Z</th><th>p90</th><th>Gate</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`;
}

/** Draw a readiness trace with a deliberate break at every missing sample. */
function drawReadiness(canvas, timeline) {
  const context = canvas.getContext('2d');
  const width = canvas.width = Math.max(canvas.clientWidth, 240);
  const height = canvas.height = 75;
  const start = timeline[0]?.timestamp_ms, end = timeline.at(-1)?.timestamp_ms;
  const line = height - 14;
  context.clearRect(0, 0, width, height);
  context.strokeStyle = '#29404a';
  context.strokeRect(1, 0, width - 2, line);
  if (!(end > start)) return;
  context.beginPath();
  let prev = null;
  for (const sample of timeline) {
    if (!Number.isFinite(sample.score)) { prev = null; continue; }
    const x = 1 + (width - 2) * (sample.timestamp_ms - start) / (end - start);
    const y = line - sample.score * line / 100;
    if (prev != null && sample.timestamp_ms - prev <= 40) context.lineTo(x, y); else context.moveTo(x, y);
    prev = sample.timestamp_ms;
  }
  context.strokeStyle = '#91e6d6';
  context.lineWidth = 2;
  context.stroke();
  context.fillStyle = '#a4b8c5';
  context.font = '10px monospace';
  context.fillText(`−${((end - start) / 1000).toFixed(2)} s`, 0, height - 2);
  context.textAlign = 'right';
  context.fillText('Now', width, height - 2);
}

/** Interpret the selected analytical layer without treating a proxy as an observed outcome. */
function inspector(frame, mode, region) {
  if (frame.status !== 'available') return `<p>${escapeHtml(words(frame.reason))}</p>`;
  const {pose, readiness: ready, spatial, vision, tactical, observed_movement: observed} = frame;
  const player = actor(frame, frame.selected_player_id);
  const target = actor(frame, tactical.target_player_id);
  const interaction = tactical.interaction === 'off_ball_opponent' ? 'Opponent off the ball'
    : words(tactical.interaction);
  const heading = `<p class="eyebrow">${escapeHtml(interaction)}</p><h2>${escapeHtml(player.name)}</h2>`;
  if (mode === 'anatomy') {
    const band = ready.quality.directional_sensitivity_band;
    const directional = Object.entries(ready.directional_scores).map(
      ([direction, score]) => labelValue(words(direction), number(score, ' / 100', 1)),
    ).join('');
    const components = Object.entries(ready.components || {}).map(([name, component]) =>
      labelValue(words(name), number(component?.score ?? component, ' / 100', 1))).join('');
    const missing = ready.quality?.missing_components?.length || 0;
    const total = Object.keys(ready.components || {}).length;
    const empirical = ready.empirical;
    const probability = Number.isFinite(empirical?.probability) ? number(empirical.probability * 100, '%', 1)
      : words(empirical?.reason || 'unavailable');
    return `${heading}<p class="twin-caption">Defensive Readiness Index · hypothesis-driven</p>
      <div class="twin-big">${number(ready.contextual_score, '', 1)}<small>Contextual score / 100</small></div>
      ${missing ? `<p class="twin-caption">${total - missing} of ${total} posture components pass the joint-quality gates.</p>` : ''}
      <dl class="twin-values">${labelValue('Descriptive posture', number(ready.descriptive_score, ' / 100', 1))}
      ${labelValue('Selected direction', number(ready.directional_score, ' / 100', 1))}
      ${labelValue('Directional sensitivity', band?.map(n => number(n, '', 1)).join(' to ') || 'Unavailable')}
      ${labelValue('Empirical movement estimate', probability)}</dl>
      ${empirical?.status === 'available' ? '<p class="twin-caption">Observed-step model · exploratory held-out match.</p>' : ''}
      <h3>Directional readiness</h3><dl class="twin-values">${directional}</dl>
      <h3>Recent readiness</h3><canvas id="twinReadinessTrace" aria-label="Recent contextual readiness scores"></canvas>
      <details><summary>Contributing posture features</summary><dl class="twin-values">${components}</dl>
        ${featuresTable(pose.profile)}</details>`;
  }
  if (mode === 'data') return `${heading}<dl class="twin-values">
    ${labelValue('Tracking sample', matchTime(frame.timestamp_ms, frame.period))}
    ${labelValue('Source frame', frame.frame)}${labelValue('Position', player.xy.map(v => number(v, ' m')).join(' / '))}
    ${labelValue('Tracking status', player.detected ? 'Detected' : 'Provider extrapolation')}
    ${labelValue('Causal velocity', player.velocity?.map(v => number(v, ' m/s')).join(' / ') || 'Unavailable')}
    ${labelValue('Causal acceleration', player.acceleration?.map(v => number(v, ' m/s²')).join(' / ') || 'Unavailable')}
    ${labelValue('Pose sample', pose.timestamp_ms == null ? 'Unavailable' : matchTime(pose.timestamp_ms, frame.period))}
    ${labelValue('Pose offset', number(pose.age_ms, ' ms', 0))}
    ${labelValue('Posture scale', words(pose.profile?.normalization))}</dl>
    <p class="twin-inline-links"><a id="twinRawTracking">Tracking explorer</a><a id="twinRawEvents">Event explorer</a></p>
    <details open><summary>Measured joints and source uncertainty</summary>${jointTable(pose)}</details>
    <details><summary>Biomechanical features and lineage</summary>${featuresTable(pose.profile, true)}</details>
    <details><summary>Model outputs and versions</summary><dl class="twin-values">
      ${labelValue('Biomechanics version', pose.profile.metric_version)}
      ${labelValue('Readiness version', ready.metric_version)}
      ${labelValue('Spatial model version', spatial.model_version)}
      ${labelValue('Visual model version', vision.model_version)}
      ${labelValue('Cover-point estimate · XY', number(spatial.cover_point?.tracking_arrival_s, ' s'))}
      ${labelValue('Cover-point estimate · pose', number(spatial.cover_point?.pose_arrival_s, ' s'))}
      ${labelValue('Observed displacement', number(observed?.displacement_m, ' m'))}
      </dl></details>`;
  if (mode === 'vision') {
    const currentTarget = vision.targets.find(item => item.player_id === tactical.target_player_id);
    return `${heading}<p class="twin-caption">Estimated visual access · experimental</p>
      <dl class="twin-values">${labelValue('Head direction', number(vision.head?.head_deg, '°', 1))}
      ${labelValue('Head uncertainty band', number(vision.head?.spread_deg, '°', 1))}
      ${labelValue('Head–torso angle', number(vision.head_torso_delta_deg, '°', 1))}
      ${labelValue('Ball access', points(vision.ball?.p_visible))}
      ${labelValue(target ? `${target.name} access` : 'Target access', points(currentTarget?.p_visible))}
      ${labelValue('Mean pitch access', points(vision.visual_coverage))}
      ${labelValue('Threat-weighted blind side', points(vision.threat_weighted_blind_side_exposure))}
      ${labelValue('High head-rotation sequences', vision.history?.high_head_rotation_run_count ?? 'Unavailable')}
      ${labelValue('Supported visual access duration', number(vision.history?.visible_supported_duration_s, ' s'))}</dl>
      <details><summary>Tracked targets</summary><dl class="twin-values">${vision.targets.map(item =>
        labelValue(`${actor(frame, item.player_id)?.name || item.player_id} · ${item.kind || item.relation || 'player'}`,
          points(item.p_visible))).join('')}</dl></details>`;
  }
  if (mode === 'team') {
    const shape = tactical.team_shape;
    const area = spatial.regions?.[region];
    const support = tactical.support.map(item =>
      labelValue(actor(frame, item.player_id)?.name || item.player_id, number(item.distance_m, ' m'))).join('');
    return `${heading}<p class="twin-caption">Defensive unit · tracking geometry and experimental spatial models</p>
      <dl class="twin-values">${labelValue('Camera-detected players', `${shape.detected} / ${shape.tracked}`)}
      ${labelValue('Recorded defensive phase', words(tactical.phase?.out_of_possession_phase) || 'Unavailable')}
      ${labelValue('Outfield width', number(shape.outfield?.width_m, ' m'))}
      ${labelValue('Outfield depth', number(shape.outfield?.depth_m, ' m'))}
      ${labelValue('Outfield mean radius', number(shape.outfield?.mean_radius_m, ' m'))}
      ${labelValue('Gaps in the deepest line', shape.deep_line_gaps_m.map(v => number(v, ' m')).join(' · ') || 'Unavailable')}
      ${labelValue('Region · XY dominance', number(area?.tracking_dominant_area_m2, ' m²', 0))}
      ${labelValue('Region · pose-hybrid dominance', number(area?.pose_dominant_area_m2, ' m²', 0))}
      ${labelValue('Region · change in control', points(area?.mean_picd_score))}
      ${labelValue('Pose-supported region cells', area ? `${area.pose_supported_cells} / ${area.n_cells}` : 'Unavailable')}
      ${labelValue('Collective visual access', points(vision.team?.visual_coverage))}</dl>
      <h3>Nearest defensive support</h3><dl class="twin-values">${support}</dl>`;
  }
  const cover = spatial.cover_point;
  const lane = spatial.lane;
  /** Highest supported defender margin along the modeled ground pass. */
  const laneMargin = name => {
    const finite = lane?.[name]?.filter(Number.isFinite);
    return number(finite?.length ? Math.max(...finite) : null, ' s');
  };
  const delta = cover?.arrival_difference_s;
  return `${heading}<p class="twin-caption">Goal-side cover point · estimated arrival</p>
    <div class="twin-big">${Number.isFinite(delta) && delta > 0 ? '+' : ''}${number(delta, ' s')}
      <small>Pose minus tracking arrival</small></div>
    <dl class="twin-values">${labelValue('Tracking arrival', number(cover?.tracking_arrival_s, ' s'))}
    ${labelValue('Pose arrival', number(cover?.pose_arrival_s, ' s'))}
    ${labelValue('Focus', target?.name || 'Unavailable')}
    ${labelValue('Distance to focus', number(tactical.target_distance_m, ' m'))}
    ${labelValue('Active engagement', words(tactical.engagement?.event_subtype) || 'Unavailable')}
    ${labelValue('Recorded engagement outcome', words(tactical.engagement?.outcome) || 'Unavailable')}
    ${labelValue('Observed displacement', number(observed?.displacement_m, ' m'))}
    ${labelValue('Pose-supported model roster',
      `${spatial.quality.pose_player_ids.length} / ${spatial.quality.tracking_player_ids?.length || 0}`)}
    ${labelValue('Best ground-pass margin · XY', laneMargin('tracking_defender_margin_s'))}
    ${labelValue('Best ground-pass margin · pose hybrid', laneMargin('pose_defender_margin_s'))}</dl>
    <p class="twin-caption">Teal dashed line shows the constant-velocity endpoint. The white endpoint uses the
      later detected tracking sample. The ground pass is a model scenario.</p>`;
}

/** Set up bounded analysis requests, analytical navigation and the sample clock. */
export function createDefensiveTwin({isReducedMotion}) {
  const view = $('twinView');
  const controls = {match: $('twinMatch'), period: $('twinPeriod'), player: $('twinPlayer'),
    target: $('twinTarget'), horizon: $('twinHorizon'), layer: $('twinLayer')};
  const $status = $('twinStatus');
  const $scrub = $('twinScrub');
  const offline = Boolean(window.posePackage);
  if (offline) {
    controls.horizon.disabled = controls.player.disabled = controls.target.disabled = true;
    $('twinPlay').hidden = true;
    $scrub.hidden = true;
    $('twinBrowse').textContent = 'Saved actions';
  }
  let params = {}, frame = null, mode = 'space', team = false, routeView = 'twin', camera = '3d';
  let request = null, active = false, playTimer = null, playing = false, openSequence = 0;
  let matchList = null, poseViewer = null, episodePage = 0;
  let highlighted = '', action = null;
  const episodeCache = new Map();
  const pitch = createTwinPitch($('twinPitch'), {onSelect: pid => {
    if (offline) $status.textContent = 'Choose a saved action to change the defender or target.';
    else void change({player: pid, target: null});
  }, onInspect});

  /** Show accessible numeric readouts for the selected or hovered pitch cell. */
  function onInspect(cell) {
    if (!cell?.xy) {
      $('twinCell').textContent = 'Select a cell for its numeric value.';
      return;
    }
    const description = cell.label || layerInfo().label || 'Layer';
    const decimals = cell.unit === 's' ? 2 : 1;
    const value = cell.unit === 'score' ? points(cell.value) : number(cell.value, ' s', decimals);
    const location = cell.xy.map(coordinate => coordinate.toFixed(1)).join(', ');
    const detail = Number.isFinite(cell.low) && Number.isFinite(cell.high)
      ? ` · heading scenario ${cell.low.toFixed(2)}–${cell.high.toFixed(2)} s` : '';
    const comparison = Number.isFinite(cell.tracking) && Number.isFinite(cell.pose)
      ? ` · XY ${cell.unit === 'score' ? points(cell.tracking) : number(cell.tracking, ' s')}`
        + ` / pose ${cell.unit === 'score' ? points(cell.pose) : number(cell.pose, ' s')}` : '';
    $('twinCell').textContent = cell.actor ? `${description} · ${location} m`
      : `${location} m · ${description} ${value}${comparison}${detail}`;
  }

  /** Write shareable hash state without causing a redundant navigation pass. */
  function save() {
    history.replaceState(null, '', twinHash(routeView, {...params, mode, layer: controls.layer.value || null}));
  }

  /** Load an unchanged source episode list at most once per match. */
  function episodes(anatomy = mode === 'anatomy') {
    const id = params.match;
    const key = `${id}:${anatomy}`;
    if (!episodeCache.has(key)) {
      const filter = anatomy ? '?anatomy=true' : '';
      episodeCache.set(key, getJSON(`/api/matches/${id}/defensive-twin/episodes${filter}`).then(r => r.episodes)
        .catch(error => { episodeCache.delete(key); throw error; }));
    }
    return episodeCache.get(key);
  }

  /** Keep original Studio context and synchronize linked routes to the current recorded sample. */
  function syncLinks() {
    const context = {match: params.match, clock: frame?.clock_ms, player: params.player, twin: 1,
      period: params.period, t: params.t, horizon: params.horizon, target: params.target};
    // The Research tabs carry the same match, time and player to their neighbours.
    for (const tab of document.querySelectorAll('#researchTabs a')) {
      if (tab.dataset.tab === 'twin') tab.href = twinHash('twin', params);
      else if (tab.dataset.tab.startsWith('lab/')) tab.href = labHash(tab.dataset.tab.split(' ')[0].slice(4), context);
    }
    $('twinArenaLink').href = arenaHash({match: params.match, period: params.period, t: params.t, player: params.player});
    const studio = $('twinStudioLink');
    studio.hidden = !params.from;
    if (params.from) studio.href = studioHash(params.match, params.from, params.step || 'compare', params.t);
    if ($('twinRawTracking')) $('twinRawTracking').href = labHash('tracking', context);
    if ($('twinRawEvents')) $('twinRawEvents').href = labHash('events', context);
  }

  /** Resolve metadata for the active layer for the UI and accessibility readout. */
  function layerInfo() {
    return TWIN_LAYERS[controls.layer.value] || {};
  }

  /** Draw measured samples using the shared 3D viewer with its 2D fallback. */
  async function renderPose(snapshot) {
    if (!poseViewer) poseViewer = await import('./pose.js');
    if (!active || frame !== snapshot || $('twinPoseFigure').hidden) return;
    const profile = snapshot.pose?.profile;
    const joints = snapshot.pose?.joints || {};
    const lens = $('twinJointSelect');
    const features = Object.entries(FORMATS).map(([id, name]) => option(`f:${id}`, name)).join('');
    lens.innerHTML = option('', 'Whole skeleton') + features
      + Object.keys(joints).map(name => option(`j:${name}`, name)).join('');
    lens.value = highlighted;
    if (!lens.value) highlighted = '';
    const id = highlighted.slice(2);
    const quality = profile?.quality?.[id];
    const selectedJoints = highlighted.startsWith('f:') ? quality?.source_joints
      : highlighted.startsWith('j:') ? [id] : [];
    poseViewer.drawPose($('twinSkeleton'), {
      joints, highlightedJoints: selectedJoints, fallbackProjection: true,
    }, camera);
    const featureUnit = id.endsWith('_deg') ? '°' : id.endsWith('_m') ? ' m' : '';
    const jointStatus = profile?.joint_quality?.[id];
    $('twinJointReadout').textContent = highlighted.startsWith('f:')
      ? `${number(profile?.features?.[id], featureUnit)} · sensitivity ${number(quality?.sensitivity, featureUnit)}`
      : highlighted.startsWith('j:') ? `p90 ${number(jointStatus?.p90_mae_cm, ' cm', 1)} · ${words(jointStatus?.status)}`
        : '';
    const measured = snapshot.pose?.status === 'available';
    $('twinPoseCaption').textContent = measured
      ? `${window.posePackage?.demo ? 'Simulated' : 'Measured'} pose at ` +
        `${matchTime(snapshot.pose.timestamp_ms, snapshot.period)} · ${snapshot.pose.age_ms} ms old.`
      : 'Measured pose unavailable at this tracking sample.';
  }

  /** Render the selected mode and update visible model/lineage labels. */
  function render() {
    const showPose = mode === 'anatomy' || mode === 'data';
    view.querySelector('.twin-layout').hidden = mode === 'anatomy' && !hasAnatomy(frame);
    $('twinEpisodeType').closest('label').hidden = mode === 'anatomy';
    const byAction = offline || mode === 'anatomy';
    $('twinBack').setAttribute('aria-label', byAction ? 'Previous situation' : 'Previous tracking sample');
    $('twinForward').setAttribute('aria-label', byAction ? 'Next situation' : 'Next tracking sample');
    $('twinBack').textContent = byAction ? 'Previous' : '−0.1 s';
    $('twinForward').textContent = byAction ? 'Next' : '+0.1 s';
    $('twinPoseFigure').hidden = !showPose;
    $('twinPitchFigure').hidden = showPose;
    $('twinLayerBar').hidden = showPose;
    $('twinScope').hidden = !['space', 'vision'].includes(mode);
    $('twinRegionLabel').hidden = mode !== 'team';
    $('twinScope').setAttribute('aria-pressed', String(team));
    for (const button of $('twinModes').querySelectorAll('button')) {
      button.setAttribute('aria-pressed', String(button.dataset.twinMode === mode));
    }
    if (!frame) return;
    const region = $('twinRegion').value;
    const note = $('twinRead');
    note.hidden = mode === 'data' || frame.status !== 'available';
    const currentAction = action && action.period === frame.period && frame.timestamp_ms >= action.timestamp_ms
      && frame.timestamp_ms <= (action.end_timestamp_ms ?? action.timestamp_ms) ? action : null;
    if (!note.hidden) note.innerHTML = coachingNote(frame, mode, currentAction, controls.layer.value, team);
    $('twinInspector').innerHTML = inspector(frame, mode, region);
    const readinessTrace = $('twinReadinessTrace');
    if (readinessTrace) drawReadiness(readinessTrace, frame.readiness.timeline || []);
    const info = layerInfo();
    /** Display the fixed palette bounds in the same units as the cell inspector. */
    const formatLimit = value => info.unit === 'score' ? points(value) : number(value, ' s', 1);
    const limits = info.range?.map(formatLimit).join(' to ');
    $('twinLegend').textContent = [info.label || 'Source tracking positions', limits].filter(Boolean).join(' · ');
    $('twinScaleStrip').dataset.layer = controls.layer.value;
    if (showPose) void renderPose(frame);
    else {
      const layer = controls.layer.value;
      const bounds = mode === 'team' ? frame.spatial?.regions?.[region]?.bounds : null;
      pitch.render(frame, {mode, layer, team, bounds, reducedMotion: isReducedMotion()});
      if (!isReducedMotion() && frame.status === 'available') {
        $('twinPitch').animate?.([{opacity: 0.76}, {opacity: 1}], {duration: 210, easing: 'ease-out'});
      }
    }
    syncLinks();
  }

  /** Options grouped by team, like the match page; one flat list when the team is unknown. */
  function grouped(actors, render) {
    /** Team name of a player, as the roster gives it. */
    const team = a => a.team_name || a.team_short || a.team || (a.side ? `${a.side[0].toUpperCase()}${a.side.slice(1)} team` : '');
    const names = [...new Set(actors.map(team))];
    if (names.length < 2) return actors.map(render).join('');
    return names.map(name => `<optgroup label="${escapeHtml(name || 'Other players')}">${actors.filter(a => team(a) === name)
      .map(render).join('')}</optgroup>`).join('');
  }

  /** Update controls without silently substituting an unavailable selected player. */
  function syncControls() {
    controls.period.innerHTML = (frame.periods || []).map(p => `<button type="button" data-period="${Number(p.period)}"
      aria-pressed="${p.period === params.period}">${p.period === 1 ? '1st half' : p.period === 2 ? '2nd half'
        : `Period ${Number(p.period)}`}</button>`).join('');
    controls.horizon.value = String(params.horizon);
    const current = frame.actors || [];
    const people = grouped(current, a => option(a.player_id, a.name));
    const missing = params.player != null && !actor(frame, params.player)
      ? option(params.player, `Player ${params.player} · off frame`) : '';
    controls.player.innerHTML = option('', 'Automatic defender') + people + missing;
    controls.player.value = String(params.player ?? '');
    const missingTarget = params.target != null && !actor(frame, params.target)
      ? option(params.target, `Player ${params.target} · off frame`) : '';
    const targets = grouped(current.filter(a => a.player_id !== params.player), a => option(a.player_id, a.name));
    controls.target.innerHTML = option('', 'Automatic target') + targets + missingTarget;
    controls.target.value = String(params.target ?? '');
    const bounds = frame.periods?.find(item => item.period === params.period);
    $scrub.min = bounds?.start_timestamp_ms ?? 0;
    $scrub.max = bounds?.end_timestamp_ms ?? 0;
    $scrub.value = frame.timestamp_ms ?? params.t;
    $('twinClock').textContent = matchTime(frame.timestamp_ms ?? params.t, params.period);
    $scrub.setAttribute('aria-valuetext', $('twinClock').textContent);
  }

  /** Fetch the snapshot for the current selection under the active request. */
  function snapshot(operation) {
    const query = {period: params.period, timestamp_ms: params.t, horizon_ms: params.horizon, cell_m: 3};
    if (params.player != null) query.player_id = params.player;
    if (params.target != null) query.target_player_id = params.target;
    return getJSON(`/api/matches/${params.match}/defensive-twin?${new URLSearchParams(query)}`,
      {signal: operation.signal});
  }

  /** Supersede stale work when the user changes match, sample, subject or prediction horizon. */
  async function load(currentSample = null) {
    request?.abort();
    const operation = request = new AbortController();
    $status.textContent = offline ? 'Reading the saved action…' : 'Analyzing the selected sample…';
    view.setAttribute('aria-busy', 'true');
    try {
      let result = currentSample ?? await snapshot(operation);
      if (request !== operation || !active) return;
      if (mode === 'anatomy' && !hasAnatomy(result)) {
        view.querySelector('.twin-layout').hidden = true;
        $status.textContent = 'Finding a situation with measured pose and readiness…';
        const rows = await episodes();
        if (request !== operation || !active) return;
        const nearest = nearestAnatomy(rows, params);
        if (nearest) {
          Object.assign(params, episodeSelection(nearest));
          result = await snapshot(operation);
          if (request !== operation || !active) return;
        }
      }
      frame = result;
      params.t = frame.timestamp_ms ?? params.t;
      params.player = frame.selected_player_id ?? params.player;
      const source = window.posePackage?.demo ? 'Simulation' : 'SkillCorner';
      const pose = window.posePackage?.demo ? 'simulated pose' : 'measured pose';
      const availability = frame.pose?.status === 'available' ? ' · ' + pose : ' · pose unavailable';
      $status.textContent = frame.status === 'available'
        ? `${matchTime(frame.timestamp_ms, frame.period)}${availability} · ${source}`
        : `Sample unavailable · ${words(frame.reason)}`;
      if (mode === 'anatomy') {
        $status.textContent = hasAnatomy(frame) ? `${$status.textContent} · readiness available`
          : 'No situations with measured pose and readiness are available for this match.';
      }
      syncControls();
      render();
      save();
    } catch (error) {
      if (request !== operation || !active || error.name === 'AbortError') return;
      $status.textContent = offline ? error.message + ' Open Saved actions to browse.' : error.message;
      frame = null;
      $('twinRead').hidden = true;
      pitch.clear();
      $('twinInspector').textContent = '';
      render();
      setPlaying(false);
    } finally {
      if (request === operation) view.removeAttribute('aria-busy');
    }
  }

  /** Navigate precomputed actions with the exact participant and target saved at each start. */
  async function stepSaved(direction, period = null) {
    const match = params.match;
    const rows = await episodes();
    if (!active || match !== params.match) return;
    const index = rows.indexOf(action);
    const time = frame?.clock_ms;
    const next = period != null ? rows.find(r => r.period === period)
      : index >= 0 ? rows[index + direction]
        : direction > 0 ? rows.find(r => r.clock_ms > time) : rows.findLast(r => r.clock_ms < time);
    if (!next) {
      $status.textContent = 'No further saved actions in this direction.';
      return;
    }
    action = next;
    Object.assign(params, episodeSelection(next));
    await load();
  }

  /** Step through available engagements when viewing Anatomy. */
  async function stepAnatomy(direction) {
    const match = params.match, time = frame?.clock_ms;
    const rows = await episodes(true);
    if (!active || mode !== 'anatomy' || match !== params.match || time !== frame?.clock_ms) return false;
    const next = direction > 0 ? rows.find(row => row.clock_ms > time) : rows.findLast(row => row.clock_ms < time);
    if (!next) return false;
    await change(episodeSelection(next));
    return true;
  }

  /** Update the analysis parameters and start a bounded request. */
  function change(patch) {
    if (['player', 'target', 'period', 'match'].some(key => key in patch)) action = null;
    params = {...params, ...patch};
    return load();
  }

  /** Select the available layer menu for each analytical mode. */
  function setMode(next, layer = null, draw = true) {
    mode = next;
    team = mode === 'team';
    const layers = MODES[mode];
    controls.layer.innerHTML = layers.map(id => option(id, TWIN_LAYERS[id]?.label || words(id))).join('');
    controls.layer.value = layers.includes(layer) ? layer : layers[0];
    if (draw) { render(); save(); }
  }

  /** Set the playhead inside the active period; a new request only starts if time changed. */
  function seek(t) {
    const bounds = frame?.periods?.find(item => item.period === params.period);
    const next = bounds ? Math.min(bounds.end_timestamp_ms, Math.max(bounds.start_timestamp_ms, t)) : t;
    if (next !== params.t) return change({t: next});
    return Promise.resolve();
  }

  /** Play successive recorded samples, allowing the active request to finish first. */
  function setPlaying(next) {
    playing = next;
    window.clearTimeout(playTimer);
    $('twinPlay').textContent = next ? 'Pause' : 'Play';
    $('twinPlay').setAttribute('aria-pressed', String(next));
    if (!playing) return;
    /** Advance only after the previous bounded snapshot has finished loading. */
    const advance = async () => {
      const previous = params.t;
      if (mode === 'anatomy') {
        if (!await stepAnatomy(1)) return setPlaying(false);
      } else {
        await seek(previous + 300);
        if (previous === params.t) return setPlaying(false);
      }
      if (playing && active) playTimer = window.setTimeout(advance, 150);
    };
    void advance();
  }

  /** Populate the episode browser using provider event categories without inventing match situations. */
  async function renderEpisodes() {
    const match = params.match;
    const query = $('twinEpisodeSearch').value.toLowerCase().trim();
    const kind = mode === 'anatomy' ? 'on_ball_engagement' : $('twinEpisodeType').value;
    try {
      const all = await episodes();
      if (match !== params.match || !$('twinEpisodesDialog').open) return;
      const rows = all.filter(row => (kind === 'all' || row.event_type === kind) &&
        `${row.player || ''} ${row.carrier || ''} ${words(row.event_subtype)}`.toLowerCase().includes(query));
      episodePage = Math.min(episodePage, Math.max(0, Math.ceil(rows.length / PAGE) - 1));
      $('twinEpisodeCount').textContent = rows.length ? `${rows.length} episodes · page ${episodePage + 1}`
        : mode === 'anatomy' ? 'No matching situations with measured pose and readiness.' : 'No matching episodes.';
      $('twinEpisodePrevious').disabled = episodePage === 0;
      $('twinEpisodeNext').disabled = (episodePage + 1) * PAGE >= rows.length;
      $('twinEpisodeList').replaceChildren(...rows.slice(episodePage * PAGE, (episodePage + 1) * PAGE).map(row => {
        const item = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'twin-episode';
        button.innerHTML = `<span>${matchTime(row.timestamp_ms, row.period)}</span><strong>
          ${escapeHtml(actionLine(row))}</strong>
          <span>${escapeHtml(words(row.event_subtype))}</span>`;
        button.addEventListener('click', () => {
          $('twinEpisodesDialog').close();
          setPlaying(false);
          action = row;
          params = {...params, ...episodeSelection(row)};
          void load().then(() => {
            if (active && action === row) $('twinModes').scrollIntoView({block: 'start'});
          });
        });
        item.append(button);
        return item;
      }));
    } catch (error) { $('twinEpisodeCount').textContent = error.message; }
  }

  /** Initialize match selection, choosing a recorded engagement when no deep link was provided. */
  async function open(route) {
    const sequence = ++openSequence;
    request?.abort();
    active = true;
    action = null;
    routeView = route.view;
    const horizon = !offline && HORIZONS.includes(route.params.horizon) ? route.params.horizon : 1000;
    params = {...route.params, horizon};
    $status.textContent = 'Loading match selection…';
    $('twinTitle').textContent = routeView === 'data' ? 'Data Explorer' : 'Defensive Twin';
    $('twinSubtitle').textContent = routeView === 'data'
      ? 'Trace a prediction back to the tracking sample, measured joints and their uncertainty.'
      : 'Choose an action, then check the route to goal, the sight line and the cover behind the press.';
    const requestedMode = params.mode !== 'data' && Object.hasOwn(MODES, params.mode) ? params.mode : 'space';
    setMode(routeView === 'data' ? 'data' : requestedMode, params.layer, false);
    try {
      matchList ??= api.matches().catch(error => { matchList = null; throw error; });
      const matches = await matchList;
      if (!active || sequence !== openSequence) return;
      if (!matches.length) return void ($status.textContent = 'Build the processed store to open match analysis.');
      if (!matches.some(match => match.match_id === params.match)) params.match = matches[0].match_id;
      controls.match.innerHTML = matches.map(match => option(match.match_id,
        `${match.home_team_name} · ${match.away_team_name}`)).join('');
      controls.match.value = String(params.match);
      if (params.period == null || params.t == null) {
        const rows = await episodes();
        if (!active || sequence !== openSequence) return;
        const first = rows.find(row => row.event_type === 'on_ball_engagement');
        Object.assign(params, {period: first?.period ?? 1, t: first?.timestamp_ms ?? 0,
          player: first?.player_id ?? null, target: first?.carrier_id ?? null, from: first?.event_id ?? null});
      }
      await load();
    } catch (error) {
      if (active && sequence === openSequence) $status.textContent = error.message;
    }
  }

  controls.match.addEventListener('change', () => {
    setPlaying(false);
    void open({view: routeView, params: {match: selectedNumber(controls.match), horizon: params.horizon, mode}});
  });
  controls.period.addEventListener('click', event => {
    const button = event.target.closest('[data-period]');
    if (!button) return;
    setPlaying(false);
    const period = Number(button.dataset.period);
    if (offline) return void stepSaved(1, period);
    const t = frame?.periods.find(item => item.period === period)?.start_timestamp_ms;
    if (t != null) void change({period, t, player: null, target: null, from: null});
  });
  controls.player.addEventListener('change', () => void change({player: selectedNumber(controls.player), target: null}));
  controls.target.addEventListener('change', () => void change({target: selectedNumber(controls.target)}));
  controls.horizon.addEventListener('change', () => void change({horizon: selectedNumber(controls.horizon)}));
  controls.layer.addEventListener('change', () => { render(); save(); });
  $('twinRegion').addEventListener('change', render);
  $('twinScope').addEventListener('click', () => { team = !team; render(); });
  $('twinModes').addEventListener('click', event => {
    const next = event.target.closest('button')?.dataset.twinMode;
    if (!next || next === mode) return;
    if (next === 'data' || routeView === 'data') {
      location.hash = twinHash(next === 'data' ? 'data' : 'twin', {...params, mode: next, layer: null});
      return;
    }
    setPlaying(false);
    setMode(next);
    void load(view.hasAttribute('aria-busy') ? null : frame);
  });
  $('twinPoseFigure').addEventListener('click', event => {
    const preset = event.target.closest('button')?.dataset.twinCamera;
    if (preset) { camera = preset; poseViewer?.setPoseView($('twinSkeleton'), camera); }
  });
  $('twinJointSelect').addEventListener('change', event => {
    highlighted = event.target.value;
    if (frame) void renderPose(frame);
  });
  $('twinPlay').addEventListener('click', () => { if (frame) setPlaying(!playing); });
  $('twinBack').addEventListener('click', () => {
    setPlaying(false);
    if (offline && mode !== 'anatomy') return void stepSaved(-1);
    void (mode === 'anatomy' ? stepAnatomy(-1) : seek(params.t - 100));
  });
  $('twinForward').addEventListener('click', () => {
    setPlaying(false);
    if (offline && mode !== 'anatomy') return void stepSaved(1);
    void (mode === 'anatomy' ? stepAnatomy(1) : seek(params.t + 100));
  });
  $scrub.addEventListener('input', () => { $('twinClock').textContent = matchTime(Number($scrub.value), params.period); });
  $scrub.addEventListener('change', () => { setPlaying(false); void seek(Number($scrub.value)); });
  $('twinBrowse').addEventListener('click', () => {
    episodePage = 0;
    $('twinEpisodesDialog').showModal();
    void renderEpisodes();
  });
  $('twinEpisodeSearch').addEventListener('input', () => { episodePage = 0; void renderEpisodes(); });
  $('twinEpisodeType').addEventListener('change', () => { episodePage = 0; void renderEpisodes(); });
  $('twinEpisodePrevious').addEventListener('click', () => { episodePage--; void renderEpisodes(); });
  $('twinEpisodeNext').addEventListener('click', () => { episodePage++; void renderEpisodes(); });

  return {open, close() {
    active = false;
    request?.abort();
    setPlaying(false);
    pitch.clear();
    poseViewer?.disposePose($('twinSkeleton'));
    view.removeAttribute('aria-busy');
  }};
}
