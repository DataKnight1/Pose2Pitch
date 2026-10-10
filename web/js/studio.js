/* Match Studio (ux_v2): one tactical episode, Observe -> Understand -> Compare -> Explain -> Evidence.

   One request per episode (precomputed bundle); the render loop does no network I/O.
   Overlays are cleared synchronously on episode change and a request token discards
   late responses, so no stale model state is drawn. */
import {api} from './api.js';
import {StudioPitch, floorIndex, focalAt} from './studio-pitch.js';
import {coverTimeChart, optionsChart} from './studio-chart.js';
import {escapeHtml} from './workspace.js';

export const STEPS = ['observe', 'understand', 'compare', 'explain', 'evidence'];
const STEP_LABEL = {observe: 'Observe', understand: 'Understand', compare: 'Compare', explain: 'Explain', evidence: 'Evidence'};
const LEVEL = {observed: ['Observed', 'chip-observed'], derived: ['Derived', 'chip-derived'], estimated: ['From pose', 'chip-estimated'],
  model: ['Model', 'chip-model'], status: ['Status', 'chip-status'], context: ['Context', 'chip-context']};
const VERB = {pressing: 'presses', pressure: 'pressures', recovery_press: 'recovery-presses', counter_press: 'counter-presses'};
/** Shorthand for document.getElementById. */
const $ = id => document.getElementById(id);

/** Format a time in ms as MM:SS.t (tenths truncated); '--:--' when missing or non-finite. */
export function clockLabel(ms) {
  if (ms == null || !Number.isFinite(ms)) return '--:--';
  const tenths = Math.floor(ms / 100);
  return `${String(Math.floor(tenths / 600)).padStart(2, '0')}:${String(Math.floor(tenths / 10) % 60).padStart(2, '0')}.${tenths % 10}`;
}
/** Number fixed to d decimals with a unit suffix; '—' for null or non-finite values. */
const fmt = (v, d = 2, unit = '') => (v == null || !Number.isFinite(Number(v)) ? '—' : `${Number(v).toFixed(d)}${unit}`);
/** Evidence-level chip HTML for a LEVEL key; the label defaults to the level's display name (escaped). */
const chip = (level, label) => `<span class="chip ${LEVEL[level]?.[1] || 'chip-status'}">${escapeHtml(label || LEVEL[level]?.[0] || level)}</span>`;

/** CSS gradient marking runs of frames with measured, resolved facing (runs break at gaps > 200 ms). */
export function poseBandGradient(focal, start, end) {
  /** Window span in ms (at least 1) and pct(t): time t as a percentage of the window (2-decimal string). */
  const span = Math.max(1, end - start), pct = t => (((t - start) / span) * 100).toFixed(2);
  const runs = [];
  for (const f of focal) {
    const on = f.facing?.torso_deg != null;
    const last = runs.at(-1);
    if (on && last && !last.closed && f.t - last.end <= 200) last.end = f.t;
    else if (on) runs.push({start: f.t, end: f.t, closed: false});
    else if (last) last.closed = true;
  }
  if (!runs.length) return 'none';
  const colour = 'rgba(195,155,255,.55)';
  const stops = runs.flatMap(r => [`transparent ${pct(r.start)}%`, `${colour} ${pct(r.start)}%`, `${colour} ${pct(r.end + 100)}%`, `transparent ${pct(r.end + 100)}%`]);
  return `linear-gradient(90deg, transparent 0%, ${stops.join(', ')}, transparent 100%)`;
}

/** Episode title '<defender> <verb> <carrier> · <clock> <period>' from a listing item; 'Episode' when none. */
export function episodeHeadline(item) {
  if (!item) return 'Episode';
  const verb = VERB[item.subtype] || 'engages';
  return `${item.defender?.short_name || 'Defender'} ${verb} ${item.carrier?.short_name || 'the carrier'} · ${item.clock} ${item.period_label}`;
}

/** Episodes passing the filter ('pose': pose not unavailable, 'shot': led to a shot) and a name search. */
export function filterEpisodes(items, filter, query = '') {
  const q = query.trim().toLowerCase();
  return items.filter(e => (filter === 'pose' ? e.pose.status !== 'unavailable' : filter === 'shot' ? e.outcome?.lead_to_shot : true)
    && (!q || `${e.defender?.short_name} ${e.carrier?.short_name}`.toLowerCase().includes(q)));
}

/** Initial filter: 'pose' if any episode has pose, else 'shot' if any led to a shot, else 'all'. */
export function defaultFilter(items) {
  return items.some(e => e.pose.status !== 'unavailable') ? 'pose' : items.some(e => e.outcome?.lead_to_shot) ? 'shot' : 'all';
}

/** Wire Match Studio (episode loading, five-step story, playback, picker, pose inspector); returns its controller. */
export function createStudio({isReducedMotion, navigate}) {
  const canvas = $('studioCanvas');
  const pitch = new StudioPitch(canvas);
  const state = {matches: null, lists: new Map(), matchId: null, episodeId: null, bundle: null, item: null, step: 'observe',
    t: 0, playing: false, speed: 1, mode: 'both', framing: 'auto', token: 0, filter: null, lastUi: 0, poseCache: new Map(),
    charts: {}, visible: false};
  let frameRequest = 0, lastNow = 0;

  // ---------- data ----------
  /** Processed match list, fetched once and cached in state. */
  async function matches() {
    if (!state.matches) state.matches = await api.matches();
    return state.matches;
  }
  /** Episode listing of a match; the request promise is cached per match and evicted on failure. */
  async function listing(matchId) {
    if (!state.lists.has(matchId)) state.lists.set(matchId, api.episodes(matchId));
    try { return await state.lists.get(matchId); } catch (error) { state.lists.delete(matchId); throw error; }
  }

  // ---------- routing ----------
  /** Show the Studio for a route: default the match, redirect to a default episode, or load or re-step the episode. */
  async function open(route) {
    state.visible = true;
    try {
      const all = await matches();
      if (!all.length) return showMessage('No processed match is available. Run the data pipeline, then reload.', null);
      const matchId = route.matchId && all.some(m => m.match_id === route.matchId) ? route.matchId : all[0].match_id;
      let episodeId = route.episodeId;
      if (!episodeId) {
        const list = await listing(matchId);
        if (list.status !== 'available') return showMessage(`Episodes are unavailable for this match: ${list.reason}.`, null);
        const pool = filterEpisodes(list.episodes, defaultFilter(list.episodes));
        episodeId = (pool[0] || list.episodes[0])?.episode_id;
        if (!episodeId) return showMessage('This match has no engagement episodes.', null);
        navigate(`#/studio/${matchId}/${episodeId}`, {replace: true});
        return;
      }
      const step = STEPS.includes(route.step) ? route.step : 'observe';
      if (state.bundle && state.matchId === matchId && state.episodeId === episodeId) {
        if (step !== state.step) setStep(step, {updateHash: false});
        return;
      }
      await loadEpisode(matchId, episodeId, step);
    } catch (error) {
      showMessage(`Match Studio could not load: ${error.message}`, () => open(route));
    }
  }

  /** Mark the Studio hidden and pause playback. */
  function close() { state.visible = false; pause(); }

  /** Fetch an episode bundle and reset the stage; overlays clear synchronously and a token drops late responses. */
  async function loadEpisode(matchId, episodeId, step) {
    const token = ++state.token;
    pause();
    state.bundle = null;
    state.matchId = matchId;
    state.episodeId = episodeId;
    pitch.setEpisode(null);                 // clear overlays synchronously
    $('storyBody').innerHTML = '<div class="skeleton" style="height:28px;width:70%"></div><div class="skeleton" style="height:90px"></div><div class="skeleton" style="height:140px"></div>';
    $('episodeStatus').replaceChildren();
    setTransportEnabled(false);
    showMessage('Loading episode…');
    try {
      const [bundle, list, all] = await Promise.all([api.episode(matchId, episodeId), listing(matchId), matches()]);
      if (token !== state.token) return;
      if (bundle.status !== 'available') return showMessage(`This episode is unavailable: ${bundle.reason}.`, null);
      state.bundle = bundle;
      state.item = list.episodes?.find(e => e.episode_id === episodeId) || null;
      state.filter = state.filter && state.filterMatch === matchId ? state.filter : defaultFilter(list.episodes || []);
      state.filterMatch = matchId;
      const match = all.find(m => m.match_id === matchId);
      $('episodeKicker').textContent = match
        ? `${match.home_team_name} ${match.home_score ?? ''}–${match.away_score ?? ''} ${match.away_team_name} · match ${matchId}` : `Match ${matchId}`;
      $('episodeHeadline').textContent = episodeHeadline(state.item || {defender: bundle.actors.defender, carrier: bundle.actors.carrier,
        subtype: bundle.subtype, clock: bundle.clock, period_label: bundle.period_label});
      renderStatus(bundle);
      const hasPose = bundle.pose.status !== 'unavailable';
      $('poseInspectButton').title = hasPose ? 'Measured 3D pose of the focal defender' : 'No measured pose in this episode';
      for (const button of document.querySelectorAll('#layerMode button')) {
        button.disabled = !hasPose && button.dataset.mode === 'pose';
        button.title = button.disabled ? 'No measured pose in this episode' : '';
      }
      if (!hasPose && state.mode === 'pose') state.mode = 'both';
      renderTimeline(bundle);
      updateEpisodeNav();
      pitch.setReducedMotion(isReducedMotion());
      pitch.setScene({framing: state.framing, mode: state.mode});
      pitch.setEpisode(bundle);
      hideMessage();
      setTransportEnabled(true);
      $('poseInspectButton').disabled = !hasPose;
      setStep(step, {updateHash: false, initial: true});
    } catch (error) {
      if (token !== state.token) return;
      showMessage(`Episode could not be loaded: ${error.message}`, () => loadEpisode(matchId, episodeId, step));
    }
  }

  // ---------- steps ----------
  /** Switch story step: stepper, pitch scene, playhead (Observe autoplays unless reduced motion), story and hash. */
  function setStep(step, {updateHash = true, initial = false} = {}) {
    if (!state.bundle) return;
    state.step = step;
    const b = state.bundle, story = b.narrative[step];
    for (const button of document.querySelectorAll('#stepper [role=tab]')) {
      const selected = button.dataset.step === step;
      button.setAttribute('aria-selected', String(selected));
      button.tabIndex = selected ? 0 : -1;
      button.classList.toggle('done', STEPS.indexOf(button.dataset.step) < STEPS.indexOf(step));
    }
    $('storyBody').setAttribute('aria-labelledby', `tab-${step}`);
    pitch.setScene({step, focusT: story.focus_t});
    const reduced = isReducedMotion();
    if (step === 'observe') {
      seek(reduced ? story.focus_t : story.play_from);
      if (!reduced) play();
    } else {
      pause();
      seek(story.focus_t);
    }
    renderStory();
    renderLegend();
    const idx = STEPS.indexOf(step);
    $('prevStep').disabled = idx === 0;
    $('nextStep').textContent = idx < STEPS.length - 1 ? `Next: ${STEP_LABEL[STEPS[idx + 1]]}` : 'Next episode';
    canvas.setAttribute('aria-label', `${$('episodeHeadline').textContent}. ${STEP_LABEL[step]}: ${story.sentences.map(s => s.text).join(' ')}`);
    if (updateHash) navigate(`#/studio/${state.matchId}/${state.episodeId}/${step}`, {replace: true, silent: true});
    if (!initial && document.activeElement?.closest?.('#stepper') == null) $('storyBody').focus({preventScroll: true});
    kick();
  }

  /** Pose-status chip (case study, inspection only or tracking only) plus the experimental-models chip. */
  function renderStatus(b) {
    const pose = b.pose.status;
    const chips = [
      pose === 'case_eligible' ? chip('estimated', 'Pose: case study (case_rule_v1)')
        : pose === 'inspectable' ? '<span class="chip chip-inspection">Pose: inspection only</span>'
          : '<span class="chip chip-status">Tracking only · no pose</span>',
      '<span class="chip chip-experimental">Models experimental</span>',
    ];
    $('episodeStatus').innerHTML = chips.join('');
  }

  /** Stage legend for the current step and layer mode; also syncs the layer buttons' aria-pressed. */
  function renderLegend() {
    const b = state.bundle, step = state.step;
    if (!b) return;
    const d = b.actors.defender?.short_name, c = b.actors.carrier?.short_name;
    const rows = [`<div class="legend-row"><i class="swatch" style="border:2px solid var(--pose);border-radius:50%"></i><span><b>${escapeHtml(d)}</b> focal defender</span></div>`,
      `<div class="legend-row"><i class="swatch" style="border:2px solid #e9eff3;border-radius:50%"></i><span><b>${escapeHtml(c)}</b> ball carrier</span></div>`];
    if (step === 'observe') rows.push('<div class="legend-row"><span>Trails: last 2 s · dashed outline: position extrapolated by tracking</span></div>');
    if (step === 'understand') {
      rows.push('<div class="legend-row"><i class="swatch swatch-feasible"></i><span>Model-feasible pass (opportunities_v1)</span></div>');
      rows.push('<div class="legend-row"><i class="swatch swatch-infeasible"></i><span>Not feasible under the model</span></div>');
      rows.push('<div class="legend-row"><i class="swatch swatch-cover"></i><span>Goal-side cover point</span></div>');
    }
    if (['compare', 'explain', 'evidence'].includes(step)) {
      if (state.mode !== 'pose') rows.push('<div class="legend-row"><i class="swatch swatch-xy"></i><span>Reach, tracking only: 0.5 · <b>1</b> · 1.5 s</span></div>');
      if (state.mode !== 'xy') rows.push(`<div class="legend-row"><i class="swatch swatch-pose"></i><span>Reach in 1 s with body orientation${b.pose.status === 'unavailable' ? ' (unavailable)' : ''}</span></div>`);
      rows.push('<div class="legend-row"><i class="swatch swatch-facing"></i><span>Measured torso facing · dashed: head</span></div>');
    }
    $('stageLegend').innerHTML = rows.join('');
    for (const button of document.querySelectorAll('#layerMode button')) button.setAttribute('aria-pressed', String(button.dataset.mode === state.mode));
  }

  /** Story sentences as a list with evidence-level chips; the first is the lead unless leadFirst is false. */
  function sentenceList(sentences, leadFirst = true) {
    return `<ul class="sentences">${sentences.map((s, i) => `<li class="${leadFirst && i === 0 ? 'lead' : ''}">${chip(s.level)}<span>${escapeHtml(s.text)}</span></li>`).join('')}</ul>`;
  }

  /** Seek buttons for the key moments (pass, engagement, reception, peak orientation, outcome) in time order. */
  function keyMomentButtons(b) {
    const km = b.key_moments, items = [];
    if (km.pass) items.push([km.pass.end_t, 'Pass played']);
    items.push([km.anchor, 'Engagement starts']);
    if (km.reception != null) items.push([km.reception, 'Pass received']);
    if (km.peak_orientation != null) items.push([km.peak_orientation, 'Largest orientation effect']);
    if (km.outcome != null) items.push([km.outcome, b.next_action?.carrier_possession?.end_type === 'shot' ? 'Shot' : 'Possession ends']);
    items.sort((a, z) => a[0] - z[0]);
    return `<div class="evidence-actions" aria-label="Key moments">${items.map(([t, label]) =>
      `<button class="btn btn-small" type="button" data-seek="${t}">${escapeHtml(label)} · ${clockLabel(t)}</button>`).join('')}</div>`;
  }

  /** Render the current step's story panel and its charts (options in Understand, cover time in Compare). */
  function renderStory() {
    const b = state.bundle, step = state.step, story = b.narrative[step];
    const head = `<p class="story-q">${STEPS.indexOf(step) + 1} · ${STEP_LABEL[step]}</p><h2>${escapeHtml(story.question)}</h2>`;
    let html = head;
    state.charts = {};
    if (step === 'observe') {
      html += sentenceList(story.sentences) + keyMomentButtons(b);
    } else if (step === 'understand') {
      html += sentenceList(story.sentences, false)
        + '<div class="story-chart" id="optionsChart"></div><p class="chart-caption">Bars: model-feasible passing options of the player on the ball, evaluated every 0.5 s (bright: the ball carrier). Click to jump.</p>';
    } else if (step === 'compare') {
      const pose = b.pose.status;
      if (pose === 'inspectable') html += `<div class="callout"><b>Inspection only</b> · below the case-study gate (${escapeHtml((b.pose.reason || '').replace(/_/g, ' '))}${b.pose.worst_core_error_cm != null ? `: ${b.pose.worst_core_error_cm.toFixed(2)} cm &gt; ${b.quality.case_rule.max_worst_core_error_cm} cm` : ''}). Model behaviour, not evidence.</div>`;
      if (pose === 'unavailable') html += '<div class="callout neutral"><b>No measured pose in this episode.</b> The comparison cannot be made here; tracking-only values are shown.</div>';
      html += '<div id="liveCompare"></div><div class="story-chart" id="coverChart"></div><p class="chart-caption">Seconds to reach the goal-side cover point: <span style="color:var(--xy)">tracking only</span> vs <span style="color:var(--pose)">with orientation</span>; shaded = time the model attributes to orientation. Gaps = no resolved facing. Click to jump.</p>'
        + sentenceList(story.sentences, false)
        + '<button class="btn btn-small" type="button" id="replayMorph">Replay the transition</button>';
    } else if (step === 'explain') {
      html += sentenceList(story.sentences, false)
        + `<details class="disclosure"><summary>Limitations (${b.limitations.length})</summary><div><ul>${b.limitations.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul></div></details>`;
    } else {
      html += sentenceList(story.sentences, false) + evidenceTable(b) + evidenceActions(b)
        + '<p class="kbd-hint"><kbd>Space</kbd> play/pause · <kbd>←</kbd>/<kbd>→</kbd> 0.1 s (<kbd>Shift</kbd> 1 s) · <kbd>1</kbd>–<kbd>5</kbd> steps · <kbd>J</kbd>/<kbd>K</kbd> episodes</p>';
    }
    $('storyBody').innerHTML = html;
    $('storyBody').scrollTop = 0;
    const range = {start: b.window.start_ms, end: b.window.end_ms, onSeek: t => { pause(); seek(t); kick(); }};
    if (step === 'understand') state.charts.options = optionsChart(
      $('optionsChart'),
      b.options,
      {...range, holderId: b.actors.carrier?.player_id}
    );
    if (step === 'compare') {
      state.charts.cover = coverTimeChart($('coverChart'), b.focal, {...range, markers: [
        {t: b.key_moments.anchor, label: 'engage'},
        ...(b.key_moments.peak_orientation != null ? [{t: b.key_moments.peak_orientation, label: 'peak', colour: 'var(--pose)'}] : [])]});
      $('replayMorph').addEventListener('click', () => { pitch.replayMorph(); kick(); });
    }
    updateLive(true);
  }

  /** Evidence table of source, pose and model lineage (versions, held-out coverage, case rule) plus raw parameters. */
  function evidenceTable(b) {
    const q = b.quality, h = q.reach_xy_held_out, v = b.model.versions, p = b.model.params;
    const rows = [
      ['Positions and ball', `${chip('observed', 'Source')} SkillCorner tracking, 10 Hz, ${b.frames.length} frames in [${clockLabel(b.window.start_ms)}, ${clockLabel(b.window.end_ms)}] ${b.period_label}; defender detected in ${fmt((q.defender_detected_share ?? 0) * 100, 0)}% of frames.`],
      ['Events', `${chip('observed', 'Source')} Dynamic Events ${b.events.map(e => `<code>${escapeHtml(e.event_id)}</code>`).join(' ')}; engagement <code>${escapeHtml(b.event_id)}</code>.`],
      ['Body pose', `${chip('estimated', 'Pose')} ${{sample: 'Official one-phase sample', full: 'Full match pose archive', none_in_window: 'No pose rows in this window'}[q.pose_source] || escapeHtml(q.pose_source)}; 25 Hz observations joined to each 10 Hz frame within ±${q.pose_tolerance_ms} ms, never interpolated. Resolved facing in ${fmt((q.facing_resolved_share ?? 0) * 100, 0)}% of frames; median worst core-joint p90 ${fmt(q.median_worst_core_error_cm, 1, ' cm')}.`],
      ['Facing', `${chip('estimated', 'Derived')} ${escapeHtml(v.facing)} (chirality + head consensus; 180° ambiguity resolved or left blank).`],
      ['Reach, tracking only', `${chip('model', 'Model')} ${escapeHtml(v.reach_xy)}; ${h ? `held-out 1 s coverage on this match ${fmt(h.coverage * 100, 1, '%')} (95% CI ${fmt(h.coverage_ci95[0] * 100, 1)}–${fmt(h.coverage_ci95[1] * 100, 1)}%, n = ${h.n.toLocaleString()}), <code>${escapeHtml(h.experiment_id)}</code>` : 'no held-out record'}.`],
      ['Reach with orientation', `${chip('model', 'Model')} ${escapeHtml(v.reach_pose)} additive turn; free angle ${p.pose.free_angle_deg}°, turn rate ${p.pose.turn_rate_deg_s}°/s — <b>uncalibrated</b>. Pose ablation <code>${escapeHtml(b.model.pose_experiment.experiment_id)}</code>: ${b.model.pose_experiment.status === 'evidence_recorded' ? `evidence recorded — ${escapeHtml(b.model.pose_experiment.summary)}` : 'pre-registered, blocked'}.`],
      ['Cover point and DRD', `${chip('model', 'Model')} ${escapeHtml(v.tactical_metrics)}: point ${p.cover_m} m from the carrier toward the defended goal; DRD = T<sub>pose</sub> − T<sub>xy</sub>.`],
      ['Passing options', `${chip('model', 'Model')} ${escapeHtml(v.opportunities)} every ${p.options_step_ms} ms for the player on the ball (Dynamic Events possession interval, else tracking possession).`],
      ['Case-study rule', `${escapeHtml(q.case_rule.version)}: outcome <b>${escapeHtml(q.case_rule.outcome.replace(/_/g, ' '))}</b> (gates: worst core p90 ≤ ${q.case_rule.max_worst_core_error_cm} cm, confidence ≥ ${q.case_rule.min_orientation_confidence}).`],
    ];
    return `<table class="evidence-table"><tbody>${rows.map(([k, v2]) => `<tr><th scope="row">${escapeHtml(k)}</th><td>${v2}</td></tr>`).join('')}</tbody></table>
      <details class="disclosure"><summary>Versions and parameters</summary><div><pre style="white-space:pre-wrap;font-family:var(--mono);font-size:11px;margin:0">${escapeHtml(JSON.stringify({versions: v, params: p, cache: b.cache}, null, 2))}</pre></div></details>`;
  }

  /** Research Lab deep link to a section at the playhead's match clock, for the focal defender and this episode. */
  function labHref(section) {
    const b = state.bundle;
    const clock = Math.round(state.t + (b.anchor_clock_ms - b.anchor_timestamp_ms));
    return `#/lab/${section}?match=${b.match_id}&clock=${clock}&player=${b.actors.defender?.player_id ?? ''}&from=${encodeURIComponent(`${b.match_id}/${b.episode_id}`)}&at=${encodeURIComponent(`${clockLabel(state.t)} ${b.period_label}`)}`;
  }

  /** Evidence-step actions: pose inspector, Research Lab and source-reader links, and the episode JSON. */
  function evidenceActions(b) {
    return `<div class="evidence-actions">
      <button class="btn btn-small" type="button" data-action="pose">Inspect measured 3D pose</button>
      <a class="btn btn-small" href="${labHref('replay')}" data-lab-link="replay">Open in Research Lab</a>
      <a class="btn btn-small" href="${labHref('readers')}" data-lab-link="readers">Source readers</a>
      <a class="btn btn-small" href="/api/matches/${b.match_id}/episodes/${encodeURIComponent(b.episode_id)}" target="_blank" rel="noopener">Episode JSON</a>
    </div>`;
  }

  /** Move chart cursors to the playhead and refresh the live tracking-vs-orientation cover-time values, if shown. */
  function updateLive(force = false) {
    const b = state.bundle;
    if (!b) return;
    state.charts.cover?.update(state.t);
    state.charts.options?.update(state.t);
    const box = $('liveCompare');
    if (box) {
      const f = focalAt(b.focal, state.t) || {};
      const raw = b.focal[Math.max(0, floorIndex(b.focal, state.t))] || {};
      const xy = raw.t_xy_s, ps = raw.t_pose_s, drd = raw.drd_s;
      const at = `<small>At ${clockLabel(raw.t)} ${b.period_label}</small>`;
      const reason = f.facing?.status === 'missing' || !f.facing ? 'no measured pose at this frame' : 'facing unresolved at this frame';
      box.innerHTML = `<div class="versus">
        <div class="metric xy"><small>Tracking only</small><strong>${fmt(xy, 2, ' s')}</strong><small>to the cover point</small></div>
        <div class="metric pose ${ps == null ? 'unavailable' : ''}"><small>With body orientation</small><strong>${ps == null ? 'not available' : fmt(ps, 2, ' s')}</strong><small>${ps == null ? escapeHtml(reason) : `torso ${fmt(raw.facing_offset_deg, 0, '°')} from that direction`}</small></div>
        <div class="metric delta">${at}<strong style="color:${drd > 0 ? 'var(--pose)' : 'var(--text)'}">${drd == null ? '—' : `${drd > 0 ? '+' : ''}${fmt(drd, 2, ' s')}`}</strong></div>
      </div>`;
    }
  }

  // ---------- time ----------
  /** Clamp t to the episode window and move the pitch, timeline, live values and open pose inspector there. */
  function seek(t) {
    const b = state.bundle;
    if (!b) return;
    state.t = Math.max(b.window.start_ms, Math.min(b.window.end_ms, t));
    pitch.setTime(state.t);
    updateTimeline();
    updateLive();
    if ($('poseInspector').open) void drawInspector();
  }
  /** Start playback (from the window start when at its end) and schedule a frame. */
  function play() {
    if (!state.bundle) return;
    if (state.t >= state.bundle.window.end_ms - 1) seek(state.bundle.window.start_ms);
    state.playing = true;
    $('studioPlay').dataset.playing = 'true';
    $('studioPlay').setAttribute('aria-label', 'Pause');
    kick();
  }
  /** Stop playback and set the play button to its paused state. */
  function pause() {
    state.playing = false;
    $('studioPlay').dataset.playing = 'false';
    $('studioPlay').setAttribute('aria-label', 'Play');
  }
  /** Request one animation frame unless one is already pending. */
  function kick() {
    if (!frameRequest) { lastNow = performance.now(); frameRequest = requestAnimationFrame(loop); }
  }
  /** Animation frame: advance the playhead by elapsed ms (capped at 100) × speed, throttle UI updates, redraw. */
  function loop(now) {
    frameRequest = 0;
    const dt = Math.min(100, now - lastNow);
    lastNow = now;
    if (state.playing && state.bundle) {
      const next = state.t + dt * state.speed;
      if (next >= state.bundle.window.end_ms) { seek(state.bundle.window.end_ms); pause(); }
      else {
        state.t = next;
        pitch.setTime(next);
        if (now - state.lastUi > 90) {
          state.lastUi = now;
          updateTimeline();
          updateLive();
        }
      }
    }
    pitch.draw(now);
    if (state.visible && (state.playing || pitch.animating(now))) frameRequest = requestAnimationFrame(loop);
    else updateTimeline();
  }

  // ---------- timeline ----------
  /** Timeline for an episode: pose-facing band, key-moment markers and slider ARIA bounds. */
  function renderTimeline(b) {
    const {start_ms: s, end_ms: e} = b.window;
    /** Window span in ms (at least 1) and pct(t): time t as a percentage of the window. */
    const span = Math.max(1, e - s), pct = t => ((t - s) / span) * 100;
    $('timelineBand').style.background = poseBandGradient(b.focal, s, e);
    $('timelineBand').title = 'Violet: measured, resolved torso facing for the focal defender';
    const km = b.key_moments, marks = [];
    if (km.pass) marks.push([km.pass.end_t, 'Pass', '']);
    marks.push([km.anchor, 'Engagement', 'key']);
    if (km.reception != null) marks.push([km.reception, 'Received', '']);
    if (km.peak_orientation != null) marks.push([km.peak_orientation, 'Largest orientation effect', 'peak']);
    if (km.outcome != null) marks.push([km.outcome, b.next_action?.carrier_possession?.end_type === 'shot' ? 'Shot' : 'Possession ends', 'key']);
    $('timelineMarkers').innerHTML = marks.filter(([t]) => t >= s && t <= e).map(([t, label, cls]) =>
      `<button type="button" class="tl-marker ${cls}" style="left:${pct(t)}%" data-seek="${t}" aria-label="${escapeHtml(label)} at ${clockLabel(t)}"><i></i><span>${escapeHtml(label)}</span></button>`).join('');
    const tl = $('studioTimeline');
    tl.setAttribute('aria-valuemin', String(s));
    tl.setAttribute('aria-valuemax', String(e));
  }
  /** Move the timeline thumb, progress bar, clock label and slider ARIA values to the playhead. */
  function updateTimeline() {
    const b = state.bundle;
    if (!b) return;
    const {start_ms: s, end_ms: e} = b.window;
    const pct = ((state.t - s) / Math.max(1, e - s)) * 100;
    $('timelineThumb').style.left = `${pct}%`;
    $('timelineProgress').style.width = `${pct}%`;
    const label = `${clockLabel(state.t)} ${b.period_label}`;
    $('studioClock').textContent = label;
    const tl = $('studioTimeline');
    tl.setAttribute('aria-valuenow', String(Math.round(state.t)));
    tl.setAttribute('aria-valuetext', label);
  }
  /** Seek to the window time under the pointer's x position on the timeline. */
  function timelineSeek(event) {
    const b = state.bundle;
    if (!b) return;
    const r = $('studioTimeline').getBoundingClientRect();
    const k = Math.max(0, Math.min(1, (event.clientX - r.left) / r.width));
    seek(b.window.start_ms + k * (b.window.end_ms - b.window.start_ms));
    kick();
  }

  // ---------- messages / transport ----------
  /** Stage message with optional Retry; a retry argument (even null) also replaces the story and disables transport. */
  function showMessage(text, retry) {
    const box = $('stageMessage');
    box.hidden = false;
    box.innerHTML = `<div><p>${escapeHtml(text)}</p>${retry ? '<button class="btn" type="button" id="stageRetry">Retry</button>' : ''}</div>`;
    if (retry) $('stageRetry').addEventListener('click', retry);
    if (retry !== undefined) { $('storyBody').innerHTML = `<div class="state-block ${retry ? 'error' : ''}">${escapeHtml(text)}</div>`; setTransportEnabled(false); }
  }
  /** Hide the stage message overlay. */
  function hideMessage() { $('stageMessage').hidden = true; }
  /** Enable or disable the playback, step and pose-inspector buttons. */
  function setTransportEnabled(on) {
    for (const id of ['studioPlay', 'studioBack', 'studioForward', 'nextStep', 'prevStep', 'poseInspectButton']) $(id).disabled = !on;
  }

  // ---------- episode navigation ----------
  /** Filtered episode list of the current match and the current episode's index in it (-1 if absent). */
  async function neighbours() {
    const list = await listing(state.matchId);
    const pool = filterEpisodes(list.episodes || [], state.filter || 'all');
    const i = pool.findIndex(e => e.episode_id === state.episodeId);
    return {pool, i};
  }
  /** Enable the previous/next episode buttons from the position in the filtered list. */
  async function updateEpisodeNav() {
    const {pool, i} = await neighbours();
    $('prevEpisode').disabled = i <= 0;
    $('nextEpisode').disabled = i < 0 || i >= pool.length - 1;
  }
  /** Navigate to the episode delta places away in the filtered list, if there is one. */
  async function stepEpisode(delta) {
    const {pool, i} = await neighbours();
    const target = pool[i + delta];
    if (target) navigate(`#/studio/${state.matchId}/${target.episode_id}`);
  }

  /** Fill the episode picker's controls from the current state, render the list and open the dialog. */
  async function openPicker() {
    const dialog = $('episodePicker');
    const all = await matches();
    $('pickerMatch').innerHTML = all.map(m => `<option value="${m.match_id}">${escapeHtml(`${m.home_team_name} v ${m.away_team_name} (${m.match_id})`)}</option>`).join('');
    $('pickerMatch').value = String(state.matchId);
    $('pickerFilter').value = state.filter || 'pose';
    $('pickerSearch').value = '';
    await renderPicker();
    dialog.showModal();
    $('pickerButtonCurrent')?.focus();
  }
  /** Render the picker list for the chosen match, filter and search (first 400), marking the current episode. */
  async function renderPicker() {
    const matchId = Number($('pickerMatch').value);
    const list = await listing(matchId);
    const items = filterEpisodes(list.episodes || [], $('pickerFilter').value, $('pickerSearch').value);
    $('pickerCount').textContent = `${items.length} of ${(list.episodes || []).length} engagement episodes`;
    $('pickerList').innerHTML = items.slice(0, 400).map(e => {
      const current = e.episode_id === state.episodeId && matchId === state.matchId;
      const status = e.pose.status === 'unavailable' ? '<span class="chip chip-status">XY</span>' : '<span class="chip chip-estimated">Pose</span>';
      return `<li><button type="button" data-episode="${escapeHtml(e.episode_id)}" ${current ? 'aria-current="true" id="pickerButtonCurrent"' : ''}>
        <span class="t">${escapeHtml(e.clock)} ${escapeHtml(e.period_label)}</span>
        <span>${escapeHtml(`${e.defender?.short_name} → ${e.carrier?.short_name}`)}<small>${escapeHtml((e.subtype || 'engagement').replace(/_/g, ' '))}${e.distance_m != null ? ` · ${e.distance_m.toFixed(1)} m` : ''}${e.outcome?.lead_to_shot ? ' · led to a shot' : ''}</small></span>
        ${status}</button></li>`;
    }).join('') || '<li class="state-block">No episode matches these filters.</li>';
    if (items.length > 400) $('pickerCount').textContent += ' (first 400 shown; refine the search)';
  }

  // ---------- 3D pose inspector ----------
  /** Draw the defender's measured pose at the playhead in the inspector; pose data and modules load lazily, cached. */
  async function drawInspector() {
    const b = state.bundle;
    if (!b) return;
    const pid = b.actors.defender?.player_id;
    const key = `${b.match_id}/${b.episode_id}/${pid}`;
    if (!state.poseCache.has(key)) {
      state.poseCache.set(key, Promise.all([
        api.episodePose(b.match_id, b.episode_id, pid),
        import('./pose-buffer.js'),
        import('./pose.js')
      ])
        .then(([data, {PoseBuffer}, poseModule]) => ({
          buffer: new PoseBuffer(data.samples), poseModule, n: data.samples.length
        })));
    }
    try {
      const {buffer, poseModule, n} = await state.poseCache.get(key);
      const s = buffer.at(pid, b.period, state.t);
      const view = document.querySelector('#inspectorViews [aria-pressed=true]')?.dataset.poseCam || '3d';
      poseModule.drawPose($('inspectorCanvas'), {joints: s.skeleton || {}, ...(s.pose || {})}, view);
      $('poseNote').textContent = !n ? `No measured pose for ${b.actors.defender?.short_name} in this episode.`
        : s.pose_status === 'missing' ? `No measured pose at ${clockLabel(state.t)}; nothing is drawn.`
          : `${b.actors.defender?.short_name} at ${clockLabel(state.t)} ${b.period_label}: ${s.pose_status === 'measured' ? 'measured sample' : s.pose_status === 'nearest' ? `nearest measured sample (${s.pose_age_ms} ms)` : 'blended between two measured samples ≤ 240 ms apart (display only)'}.`;
    } catch (error) {
      $('poseNote').textContent = `Pose could not be loaded: ${error.message}`;
    }
  }

  // ---------- events ----------
  document.querySelectorAll('#stepper [role=tab]').forEach((button, index, all) => {
    button.addEventListener('click', () => setStep(button.dataset.step));
    button.addEventListener('keydown', event => {
      const moves = {ArrowRight: 1, ArrowLeft: -1};
      if (!(event.key in moves) && event.key !== 'Home' && event.key !== 'End') return;
      event.preventDefault();
      const next = event.key === 'Home'
        ? 0
        : event.key === 'End' ? all.length - 1 : (index + moves[event.key] + all.length) % all.length;
      all[next].focus();
      setStep(all[next].dataset.step);
    });
  });
  $('prevStep').addEventListener('click', () => { const i = STEPS.indexOf(state.step); if (i > 0) setStep(STEPS[i - 1]); });
  $('nextStep').addEventListener('click', () => {
    const i = STEPS.indexOf(state.step);
    if (i < STEPS.length - 1) setStep(STEPS[i + 1]); else void stepEpisode(1);
  });
  $('studioPlay').addEventListener('click', () => (state.playing ? pause() : play()));
  $('studioBack').addEventListener('click', () => { pause(); seek(state.t - 100); kick(); });
  $('studioForward').addEventListener('click', () => { pause(); seek(state.t + 100); kick(); });
  $('studioSpeed').addEventListener('change', e => { state.speed = Number(e.target.value); });
  $('prevEpisode').addEventListener('click', () => void stepEpisode(-1));
  $('nextEpisode').addEventListener('click', () => void stepEpisode(1));
  $('episodePickerButton').addEventListener('click', () => void openPicker());
  for (const id of ['pickerMatch', 'pickerFilter']) $(id).addEventListener('change', () => void renderPicker());
  $('pickerSearch').addEventListener('input', () => void renderPicker());
  $('pickerList').addEventListener('click', event => {
    const button = event.target.closest('[data-episode]');
    if (!button) return;
    const matchId = Number($('pickerMatch').value);
    state.filter = $('pickerFilter').value;
    state.filterMatch = matchId;
    $('episodePicker').close();
    navigate(`#/studio/${matchId}/${button.dataset.episode}`);
  });
  document.querySelectorAll('#layerMode button').forEach(button => button.addEventListener('click', () => {
    state.mode = button.dataset.mode;
    pitch.setScene({mode: state.mode, pinnedReach: true});
    renderLegend();
    kick();
  }));
  $('frameToggle').addEventListener('click', () => {
    state.framing = state.framing === 'auto' ? 'full' : 'auto';
    $('frameToggle').setAttribute('aria-pressed', String(state.framing === 'full'));
    pitch.setScene({framing: state.framing});
    kick();
  });
  $('poseInspectButton').addEventListener('click', () => { $('poseInspector').showModal(); void drawInspector(); });
  $('storyBody').addEventListener('click', event => {
    const seekButton = event.target.closest('[data-seek]');
    if (seekButton) { pause(); seek(Number(seekButton.dataset.seek)); kick(); }
    if (event.target.closest('[data-action=pose]')) { $('poseInspector').showModal(); void drawInspector(); }
  });
  $('timelineMarkers').addEventListener('click', event => {
    const marker = event.target.closest('[data-seek]');
    if (marker) { event.stopPropagation(); pause(); seek(Number(marker.dataset.seek)); kick(); }
  });
  document.querySelectorAll('#inspectorViews button').forEach(button => button.addEventListener('click', async () => {
    document.querySelectorAll('#inspectorViews button').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    const cached = state.poseCache.get(`${state.bundle?.match_id}/${state.bundle?.episode_id}/${state.bundle?.actors.defender?.player_id}`);
    if (cached) (await cached).poseModule.setPoseView($('inspectorCanvas'), button.dataset.poseCam);
    void drawInspector();
  }));
  let scrubbing = false, resume = false;
  const tl = $('studioTimeline');
  tl.addEventListener('pointerdown', event => {
    if (event.target.closest('.tl-marker')) return;
    scrubbing = true; resume = state.playing; pause();
    tl.setPointerCapture(event.pointerId);
    timelineSeek(event);
  });
  tl.addEventListener('pointermove', event => { if (scrubbing) timelineSeek(event); });
  /** End a timeline scrub, resuming playback if it was playing when the scrub began. */
  const endScrub = () => { if (scrubbing) { scrubbing = false; if (resume) play(); } };
  tl.addEventListener('pointerup', endScrub);
  tl.addEventListener('pointercancel', endScrub);
  tl.addEventListener('keydown', event => {
    const b = state.bundle;
    if (!b) return;
    const step = event.shiftKey ? 1000 : 100;
    const keys = {ArrowRight: step, ArrowUp: step, ArrowLeft: -step, ArrowDown: -step, PageUp: 1000, PageDown: -1000};
    if (event.key in keys) { event.preventDefault(); pause(); seek(state.t + keys[event.key]); kick(); }
    if (event.key === 'Home') { event.preventDefault(); pause(); seek(b.window.start_ms); kick(); }
    if (event.key === 'End') { event.preventDefault(); pause(); seek(b.window.end_ms); kick(); }
  });
  document.addEventListener('keydown', event => {
    if (
      !state.visible || !state.bundle || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey
    ) return;
    if (document.querySelector('dialog[open]') || /INPUT|SELECT|TEXTAREA/.test(event.target.tagName)) return;
    if (event.target.closest?.('#studioTimeline, #stepper')) return;
    if (event.code === 'Space' && !/BUTTON|A/.test(event.target.tagName)) {
      event.preventDefault();
      state.playing ? pause() : play();
    }
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      if (/BUTTON|A/.test(event.target.tagName) && event.target.closest('.story-body')) return;
      event.preventDefault();
      pause();
      seek(state.t + (event.key === 'ArrowLeft' ? -1 : 1) * (event.shiftKey ? 1000 : 100));
      kick();
    } else if (/^[1-5]$/.test(event.key)) setStep(STEPS[Number(event.key) - 1]);
    else if (event.key === 'j' || event.key === 'J') void stepEpisode(-1);
    else if (event.key === 'k' || event.key === 'K') void stepEpisode(1);
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });

  return {
    open, close,
    /** Apply the reduced-motion preference to the pitch, pausing playback when it is on. */
    setReducedMotion(value) { pitch.setReducedMotion(value); if (value) pause(); kick(); },
    redraw: kick,
    /** The Studio's internal state object. */
    get state() { return state; },
  };
}
