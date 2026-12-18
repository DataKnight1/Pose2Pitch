import {escapeHtml} from './workspace.js';

const ARMS = {
  M0: 'Tracking', M1: 'Tracking + torso', M2: 'Tracking + posture', M3: 'Tracking + torso + posture',
  M4: 'Tracking + visual access', M5: 'All features',
};
const OUTCOMES = {
  direction_change: 'Direction change', reactive_acceleration: 'Reactive acceleration', containment: 'Containment',
  possession_gain: 'Defending team gains possession', pass_interception: 'Observed pass interception',
};
const POSTURE_TERMS = {
  mean_knee_flexion_deg: 'Mean knee flexion', stance_width_m: 'Stance width', pelvis_height_m: 'Relative pelvis height',
  trunk_lean_deg: 'Trunk inclination', shoulder_hip_separation_deg: 'Hip–shoulder separation',
  knee_flexion_asymmetry_deg: 'Knee flexion asymmetry',
};

/** Fixed precision with an explicit unavailable value. */
const fixed = (value, places = 3) => Number.isFinite(value) ? Number(value).toFixed(places) : '—';

/** Signed values for an error contrast (negative is a reduction). */
function signed(value, places = 4) {
  if (!Number.isFinite(value)) return '—';
  return value > 0 ? `+${fixed(value, places)}` : fixed(value, places);
}

/** Format the paired block-bootstrap interval with a visible unavailable state. */
const interval = ci => ci?.every(Number.isFinite) ? `${signed(ci[0])} to ${signed(ci[1])}` : '—';

/** Use the native table semantics for screen readers and horizontal overflow. */
function table(caption, heads, rows) {
  return `<div class="data-table-wrap"><table class="data-table twin-research-table">
    <caption>${escapeHtml(caption)}</caption><thead><tr>${heads.map(h => `<th scope="col">${h}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(([name, ...values]) => `<tr><th scope="row">${name}</th>
      ${values.map(v => `<td>${v ?? '—'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

/** Movement results for the selected match and horizon. */
function movementView(movement) {
  const maximum = Math.max(...Object.values(movement).map(arm => arm.mae_m), 1e-6);
  const baseline = movement.M0.mae_m / maximum * 100;
  const rows = Object.entries(movement).map(([name, metrics]) => {
    const contrast = metrics.vs_m0_mae_m;
    return [ARMS[name], fixed(metrics.mae_m), fixed(metrics.rmse_m), fixed(metrics.median_error_m),
      fixed(metrics.direction_mae_deg, 1), name === 'M0' ? 'Reference' : signed(contrast.delta),
      name === 'M0' ? '—' : interval(contrast.ci95),
      `${fixed(metrics.reach_region?.radius_m)} m / ${fixed(metrics.reach_region?.test_coverage * 100, 1)}%`];
  });
  const bars = Object.entries(movement).map(([name, metrics]) => `
    <div class="twin-research-bar-row ${name === 'M0' ? 'research-baseline' : ''}">
      <span>${ARMS[name]}</span><div class="twin-research-bar-track">
        <div class="twin-research-bar" style="--bar-width:${metrics.mae_m / maximum * 100}%"></div>
      </div><strong>${fixed(metrics.mae_m)} m</strong>
    </div>`).join('');
  const posture = movement.M2.vs_m0_mae_m;
  return `<div class="twin-research-movement">
    <div class="twin-research-figure">
      <h3>Displacement error</h3>
      <p class="chart-caption">Mean distance between predicted and observed position. Shorter is better.</p>
      <div class="twin-research-bars" style="--reference:${baseline}%" aria-hidden="true">${bars}</div>
    </div>
    <div class="twin-research-estimate"><span>Posture vs tracking</span>
      <strong>${signed(posture.delta)} <small>m</small></strong>
      <p>Paired 95% interval ${interval(posture.ci95)} m</p>
    </div>
    </div>${table('Movement scores on identical eligible engagements',
    ['Model', 'MAE (m)', 'RMSE (m)', 'Median (m)', 'Direction MAE (°)', 'Δ MAE (m)', 'Paired 95% interval (m)',
      'Residual radius / coverage'], rows)}`;
}

/** Accuracy summaries for secondary endpoint outcomes. */
function outcomeView(outcomes) {
  const results = Object.entries(OUTCOMES).map(([key, title]) => {
    const value = outcomes[key];
    if (value?.status !== 'evaluated') return [title, 'Unavailable', '—', '—', '—', '—', '—'];
    const b = value.models.M0;
    const p = value.models.M5;
    return [title, `${p.n.toLocaleString()} (${p.positives} positive)`, fixed(b.log_loss), fixed(p.log_loss),
      fixed(p.brier), fixed(p.roc_auc), fixed(p.average_precision)];
  });
  return table('Secondary outcomes. Counts identify sparse observed labels.',
    ['Outcome', 'Held-out cases', 'Tracking log loss', 'All features log loss', 'Brier', 'ROC-AUC', 'Avg. precision'], results);
}

/** Cohort-conditioned probabilities and reliability bins for empirical DRI. */
function readinessView(item) {
  if (item?.status !== 'evaluated') return '<p>Directional outcome could not be estimated for this fold.</p>';
  const results = Object.entries(item.models).map(([name, model]) => [ARMS[name], fixed(model.log_loss),
    fixed(model.brier), fixed(model.ece), fixed(model.roc_auc), fixed(model.average_precision),
    name === 'M0' ? 'Reference' : signed(model.vs_m0_log_loss.delta),
    name === 'M0' ? '—' : interval(model.vs_m0_log_loss.ci95)]);
  const bins = item.models.M3?.calibration || [];
  const modelTerms = item.models.M3?.parameters?.features || [];
  const termLabels = modelTerms.map(p => escapeHtml(p.replaceAll('_', ' '))).join(' · ');
  return `<p class="chart-caption">Each episode is evaluated in eight nominated directions. The positive outcome needs
    at least 1.0 m/s of projected observed progress and 0.25 m/s of excess over the initial velocity projection.
    Reliability describes this outcome on the observed engagement cohort.</p>
    ${table('Directional movement outcome',
    ['Model', 'Log loss', 'Brier', 'ECE', 'ROC-AUC', 'Avg. precision', 'Δ log loss', 'Paired 95% interval'], results)}
    ${bins.length ? table('Pose-enriched reliability bins', ['Bin', 'Count', 'Mean estimate', 'Observed share'],
    bins.map(row => [row.bin.map(v => fixed(v, 1)).join('–'), row.n.toLocaleString(), fixed(row.mean_p),
      fixed(row.observed)])) : ''}
    <p class="chart-caption">Fitted terms</p><p class="twin-research-terms">${termLabels}</p>`;
}

/** Feature contribution, strict pose gate and contextual failure diagnostics. */
function ablationView(item, strict) {
  const entries = Object.entries(item.ablation.posture_leave_one_out_m).map(([key, value]) => [
    POSTURE_TERMS[key] || escapeHtml(key), signed(value.delta), interval(value.ci95),
  ]);
  const temporal = item.ablation.temporal;
  const subset = Object.entries(item.diagnostics || {}).map(([key, metrics]) => [
    escapeHtml(key.replace(':', ' · ').replaceAll('_', ' ')), metrics.n.toLocaleString(), fixed(metrics.m0_mae_m),
    fixed(metrics.m2_mae_m), metrics.m3_worse_by_half_m,
  ]);
  return `<p class="chart-caption">Each refit drops one feature from posture + torso. Positive error change means the
    omitted feature helped this fold.</p>
    ${table('Leave-one-out posture contribution', ['Feature dropped', 'Δ MAE (m)', 'Paired 95% interval (m)'], entries)}
    <p class="chart-caption">Temporal posture · ${temporal.n_test.toLocaleString()} matched held-out engagements
    ${temporal.status === 'evaluated' ? `· Δ MAE ${signed(temporal.vs_static_m3_mae_m.delta)} m
      (${interval(temporal.vs_static_m3_mae_m.ci95)} m)` : '· comparison unavailable'}</p>
    <p class="chart-caption">12 cm joint-error gate · ${strict?.n_test ?? 0} matched held-out engagements
      ${strict?.status === 'evaluated' ? `· Δ MAE ${signed(strict.posture_vs_xy_mae_m.delta)} m` : '· comparison unavailable'}</p>
    ${table('Context and failures', ['Cohort', 'Cases', 'Tracking MAE (m)', 'Posture MAE (m)',
      'Torso + posture misses ≥0.5 m more than tracking'], subset)}`;
}

/** Show reachability-supported coverage and area at the selected horizon, with its separate visual comparison. */
function spatialStudy(record, matchId, horizon) {
  const fold = record?.metrics?.folds?.find(item => item.held_out_match === matchId);
  const results = fold?.horizons?.[horizon];
  if (results?.status !== 'evaluated') return '';
  const names = {position: 'Position', velocity: 'Velocity', tracking: 'Tracking + acceleration', pose: 'Pose'};
  /** Convert a finite coverage proportion to display percent. */
  const percent = value => Number.isFinite(value) ? `${fixed(value * 100, 1)}%` : '—';
  const rows = Object.entries(results.models).map(([name, model]) => [names[name],
    percent(model.raw_coverage), percent(model.calibrated_coverage),
    fixed(model.calibrated_threshold_s), fixed(model.calibrated_mean_area_m2, 1)]);
  const area = results.pose_minus_tracking_area_m2;
  const visual = fold.visual_containment_1s;
  const delta = visual?.visual_minus_tracking_log_loss;
  return `<details class="disclosure"><summary>Directional reachability and visual access study</summary>
    <p class="chart-caption">${results.n_test} held-out engagements. Thresholds target 90% coverage on the training match.
    Areas describe regions around the observed movement. The modeled ball-control overlays are hypothesis-driven.</p>
    ${table('Observed endpoint coverage and reachable area', ['Model', 'Raw coverage', 'Held-out calibrated coverage',
      'Threshold (s)', 'Mean area (m²)'], rows)}
    <p>Pose minus tracking area ${signed(area?.[0], 2)} m² · paired 95% interval
      ${interval(area?.slice(1))} m². Fold criterion ${results.protocol_criterion_met ? 'met' : 'missed'}.</p>
    ${delta ? `<p>Visual access and subsequent 1 s containment (${visual.n_test} episodes):
      added access changed log loss by ${signed(delta[0])}, paired 95% interval ${interval(delta.slice(1))}.
      Access measures modeled sight lines.</p>` : ''}
    <p class="chart-caption">Exploratory · record <code>${escapeHtml(record.experiment_id)}</code></p></details>`;
}

/** Render and wire the controls for the Defensive Twin research report. */
export function mountTwinResearch(host, payload) {
  const data = payload?.metrics || payload;
  host.className = 'twin-research';
  if (!data?.folds?.length || data.not_evidence) {
    host.innerHTML = `<h2>Defensive Twin movement study</h2>
      <p class="chart-caption">The full-pose exploratory run record is currently unavailable.</p>`;
    return;
  }
  const folds = data.folds;
  const horizons = Object.keys(folds[0].horizons || {}).map(Number).sort((a, b) => a - b);
  host.innerHTML = `<header class="twin-research-heading"><div>
      <h2>Does posture improve the prediction?</h2>
      <p>The six models predict how far a defender moves during an engagement with the ball carrier.</p></div>
      <span class="twin-research-status">Exploratory · full pose archives</span></header>
    <div class="twin-research-controls">
      <label>Held-out match <select data-study-match>${folds.map((fold, i) =>
    `<option value="${i}">${escapeHtml(String(fold.held_out_match))}</option>`).join('')}</select></label>
      <label>Time horizon <select data-study-horizon>${horizons.map(ms =>
    `<option value="${ms}" ${ms === 1000 ? 'selected' : ''}>${(ms / 1000).toFixed(1)} s</option>`).join('')}</select></label>
      <p class="chart-caption" data-study-coverage aria-live="polite"></p>
    </div><div data-study-body></div>
    <p class="twin-research-method chart-caption">Each fold trains on the other match. Features end at the anchor.
      Paired intervals resample 30-second blocks within the held-out match. The two matches informed earlier research,
      and camera coverage varies across engagements. Wider generalization requires independent matches.</p>`;
  const match = host.querySelector('[data-study-match]');
  const horizon = host.querySelector('[data-study-horizon]');
  const coverage = host.querySelector('[data-study-coverage]');
  const body = host.querySelector('[data-study-body]');

  /** Render the current fold without replacing the controls or moving focus. */
  const render = () => {
    const fold = folds[Number(match.value)];
    const result = fold.horizons[horizon.value];
    const sample = data.coverage?.default?.[fold.held_out_match];
    coverage.textContent = `${result.n_test.toLocaleString()} held-out · ${result.n_train.toLocaleString()} training${
      sample ? ` · ${sample.complete_features.toLocaleString()} of ${sample.anchors.toLocaleString()} eligible at anchor` : ''}`;
    if (result.status !== 'evaluated') {
      body.innerHTML = '<p class="state-block">No paired observations survived the pose and tracking gates for this fold.</p>';
      return;
    }
    body.innerHTML = `${movementView(result.movement)}
      <details class="disclosure"><summary>Directional empirical readiness</summary>${readinessView(result.empirical_dri)}</details>
      <details class="disclosure"><summary>Secondary outcomes</summary>${outcomeView(result.outcomes)}</details>
      ${result.ablation ? `<details class="disclosure"><summary>Posture ablation, uncertainty and failure cases</summary>
        ${ablationView(result, fold.strict_joint_gate)}</details>` : ''}
      ${spatialStudy(payload?.spatial_evaluation, fold.held_out_match, horizon.value)}`;
  };
  match.addEventListener('change', render);
  horizon.addEventListener('change', render);
  render();
}
