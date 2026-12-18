/* Match Studio (ux_v2): one tactical episode, Observe -> Understand -> Compare -> Explain -> Evidence.

   One request per episode (precomputed bundle); the render loop does no network I/O.
   Overlays are cleared synchronously on episode change and a request token discards
   late responses, so no stale model state is drawn. */
import {api} from './api.js';
import {coachName, coachStory, comparisonSample} from './coach-story.js';
import {StudioPitch, floorIndex, focalAt} from './studio-pitch.js';
import {coverTimeChart, optionsChart} from './studio-chart.js';
import {escapeHtml} from './workspace.js';
import {arenaHash, readMoment, studioHash, twinHash} from './router.js';
import {clockOf, frameAt} from './playback.js';

// Three parts, each with one message. Older links name five steps; they open the part that now holds them.
const STEPS = ['observe', 'compare', 'evidence'];
const PART_OF = {observe: 'observe', understand: 'observe', compare: 'compare', explain: 'compare', evidence: 'evidence'};
const STEP_LABEL = {observe: 'The play', compare: 'Cover & turn', evidence: 'Evidence'};
const LEVEL = {observed: ['Observed', 'chip-observed'], derived: ['Derived', 'chip-derived'], estimated: ['From pose', 'chip-estimated'],
  model: ['Model', 'chip-model'], status: ['Status', 'chip-status'], context: ['Context', 'chip-context']};
const VERB = {pressing: 'presses', pressure: 'pressures', recovery_press: 'recovery-presses', counter_press: 'counter-presses'};
const PICKER_PAGE_SIZE = 30;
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
  const state = {matches: null, lists: new Map(), matchId: null, episodeId: null, bundle: null, episodes: [], step: 'observe',
    t: 0, playing: false, speed: 1, mode: 'both', framing: 'auto', token: 0, filter: null, lastUi: 0, poseCache: new Map(),
    charts: {}, visible: false};
  let frameRequest = 0, lastNow = 0;
  let pickerPage = 0, pickerRequest = 0;

  // ---------- data ----------
  /** Processed match list, fetched once and cached in state. */
  async function matches() {
    state.matches ??= api.matches().catch(error => { state.matches = null; throw error; });
    return await state.matches;
  }
  /** Episode listing of a match; the request promise is cached per match and evicted on failure. */
  async function listing(matchId) {
    if (!state.lists.has(matchId)) {
      state.lists.set(matchId, api.episodes(matchId).catch(error => { state.lists.delete(matchId); throw error; }));
    }
    return await state.lists.get(matchId);
  }

  /** Groups of similar duels, once per match. */
  async function clusters(matchId) {
    if (!state.clusters?.has(matchId)) {
      state.clusters ??= new Map();
      const request = api.duelClusters(matchId).catch(error => { state.clusters.delete(matchId); throw error; });
      state.clusters.set(matchId, request);
    }
    return await state.clusters.get(matchId);
  }

  const previews = [];
  /** Detach resize observers when leaving a duel. Late responses also check their episode token. */
  function clearExamples() {
    for (const board of previews) board.resizeObserver.disconnect();
    previews.length = 0;
    $('similarDuels').hidden = true;
    $('similarList').replaceChildren();
  }

  /** Render each neighbour at its own engagement start, using the same tracking renderer as the main board. */
  async function showSimilar(matchId, episodeId) {
    const source = state.bundle;
    const box = $('similarDuels');
    try {
      const [groups, list] = await Promise.all([clusters(matchId), listing(matchId)]);
      if (source !== state.bundle) return;
      const own = groups.duels?.[episodeId];
      const group = groups.groups?.find(g => g.id === own?.group);
      if (!own) return;
      const episodes = new Map((list.episodes || []).map(e => [e.episode_id, e]));
      const ids = own.neighbours.filter(id => episodes.has(id)).slice(0, 3);
      if (!ids.length) return;
      box.hidden = false;
      const typical = group ? `${group.label} · ${group.size} duels in this group. ` : '';
      const start = source.summary?.anchor;
      const reference = Number.isFinite(start?.distance_to_carrier_m) && Number.isFinite(start.speed_mps)
        ? `${coachName(source.actors.defender, 'The defender')} started ${fmt(start.distance_to_carrier_m, 1, ' m')} `
          + `from the ball carrier, moving at ${fmt(start.speed_mps, 1, ' m/s')}. ` : '';
      $('similarGroup').textContent = typical + reference + 'These are the closest starts across the match. The model compares '
        + 'the ball carrier’s position and width, the gap, both players’ speeds and how fast the gap is closing. '
        + 'Outcomes do not affect similarity.';
      $('similarList').innerHTML = ids.map(id => {
        const item = episodes.get(id);
        const label = groups.duels[id]?.group === own.group ? 'Same group' : 'Nearby example from another group';
        return `<li><a class="similar-duel" href="${escapeHtml(studioHash(matchId, id, 'observe'))}">
          <small>${label}</small><b>${escapeHtml(episodeHeadline(item))}</b>
          <canvas hidden aria-label="Positions at the start of this duel"></canvas>
          <span>Loading starting positions…</span></a></li>`;
      }).join('');
      const links = [...$('similarList').querySelectorAll('a')];
      for (const [i, id] of ids.entries()) {
        const link = links[i], caption = link.querySelector('span');
        try {
          const other = await api.episode(matchId, id);
          if (source !== state.bundle) return;
          const anchor = other.summary?.anchor;
          if (!anchor || !other.frames?.some(f => f.t === anchor.t)) throw new Error('No anchor');
          const canvas = link.querySelector('canvas');
          canvas.hidden = false;
          const board = new StudioPitch(canvas, true);
          previews.push(board);
          board.setReducedMotion(true);
          board.setTime(anchor.t);
          board.setEpisode(other);
          const gap = fmt(anchor.distance_to_carrier_m, 1, ' m');
          const speed = fmt(anchor.speed_mps, 1, ' m/s');
          caption.textContent = `Gap ${gap} · Defender ${speed}. ${coachStory(other).result}`;
        } catch {
          caption.textContent = 'Positions unavailable. Open the duel to inspect its record.';
        }
      }
    } catch {
      if (source === state.bundle) box.hidden = true;
    }
  }

  /** Speak the coaching account rather than reading a table of numbers. */
  function narrate() {
    const voice = window.speechSynthesis;
    if (!voice || !state.bundle) return;
    if (voice.speaking) { voice.cancel(); $('narrate').setAttribute('aria-pressed', 'false'); return; }
    const story = coachStory(state.bundle, focalAt(state.bundle.focal, state.t));
    const text = state.step === 'observe' ? `${story.play} ${story.result} ${story.question}`
      : state.step === 'compare' ? `${story.play} ${story.cover} ${story.turn} ${story.scan} ${story.result}`
        : `${story.result} This duel is a single example. Use the held-out match results below to assess the model.`;
    const speech = new SpeechSynthesisUtterance(text);
    speech.lang = 'en-GB';
    const voices = voice.getVoices().filter(v => v.localService && /^en[-_]/.test(v.lang));
    const local = voices.find(v => v.lang === 'en-GB') || voices[0];
    if (window.posePackage && !local) {
      $('episodeStatus').textContent = 'Local English narration unavailable. Read the coaching notes below.';
      return;
    }
    if (local) speech.voice = local;
    speech.rate = .96;
    speech.addEventListener('error', () => $('narrate').setAttribute('aria-pressed', 'false'));
    speech.addEventListener('end', () => $('narrate').setAttribute('aria-pressed', 'false'));
    $('narrate').setAttribute('aria-pressed', 'true');
    voice.speak(speech);
  }

  // ---------- routing ----------
  /** Show the Studio for a route: default the match, redirect to a default episode, or load or re-step the episode. */
  async function open(route) {
    state.visible = true;
    const token = ++state.token;
    try {
      const all = await matches();
      if (token !== state.token) return;
      if (!all.length) return showMessage('No processed match is available. Run the data pipeline, then reload.', null);
      const matchId = route.matchId && all.some(m => m.match_id === route.matchId) ? route.matchId : all[0].match_id;
      let episodeId = route.episodeId;
      if (!episodeId) {
        const list = await listing(matchId);
        if (token !== state.token) return;
        if (list.status !== 'available') return showMessage(`Episodes are unavailable for this match: ${list.reason}.`, null);
        const pool = filterEpisodes(list.episodes, defaultFilter(list.episodes));
        episodeId = (pool[0] || list.episodes[0])?.episode_id;
        if (!episodeId) return showMessage('This match has no engagement episodes.', null);
        navigate(studioHash(matchId, episodeId), {replace: true});
        return;
      }
      const step = PART_OF[route.step] || 'observe';
      const timestamp = readMoment(route.params.t);
      if (state.bundle && state.matchId === matchId && state.episodeId === episodeId) {
        if (step !== state.step || timestamp != null) setStep(step, {updateHash: false, timestamp});
        return;
      }
      await loadEpisode(matchId, episodeId, step, timestamp);
    } catch (error) {
      if (token !== state.token) return;
      showMessage(`Match Studio could not load: ${error.message}`, () => open(route));
    }
  }

  /** Mark the Studio hidden and pause playback. */
  function close() {
    window.speechSynthesis?.cancel();
    if (!state.visible) return;
    state.visible = false;
    ++state.token;
    for (const id of ['episodePicker', 'shareSheet', 'poseInspector']) if ($(id).open) $(id).close();
    pause();
  }

  /** Fetch an episode bundle and reset the stage; overlays clear synchronously and a token drops late responses. */
  async function loadEpisode(matchId, episodeId, step, timestamp) {
    const token = ++state.token;
    pause();
    if (state.bundle) window.scrollTo({top: 0, behavior: 'instant'});
    clearExamples();
    window.speechSynthesis?.cancel();
    $('narrate').setAttribute('aria-pressed', 'false');
    state.bundle = null;
    state.matchId = matchId;
    state.episodeId = episodeId;
    $('episodeHeadline').textContent = 'Loading episode…';
    $('episodeKicker').textContent = `Match ${matchId}`;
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
      state.episodes = list.episodes || [];
      const item = state.episodes.find(e => e.episode_id === episodeId);
      state.filter = state.filter && state.filterMatch === matchId ? state.filter : defaultFilter(list.episodes || []);
      state.filterMatch = matchId;
      const match = all.find(m => m.match_id === matchId);
      $('episodeKicker').textContent = match
        ? `${match.home_team_name} ${match.home_score ?? ''}–${match.away_score ?? ''} ${match.away_team_name} · match ${matchId}` : `Match ${matchId}`;
      $('episodeHeadline').textContent = episodeHeadline(item || {defender: bundle.actors.defender, carrier: bundle.actors.carrier,
        subtype: bundle.subtype, clock: bundle.clock, period_label: bundle.period_label});
      renderStatus(bundle);
      const hasPose = bundle.pose.status !== 'unavailable';
      $('duelGoal').textContent = coachStory(bundle).question;
      void showSimilar(matchId, episodeId);
      for (const button of document.querySelectorAll('#layerMode button')) {
        button.disabled = !hasPose && button.dataset.mode === 'pose';
        button.title = button.disabled ? 'No measured pose in this episode' : '';
      }
      if (!hasPose && state.mode === 'pose') state.mode = 'both';
      renderTimeline(bundle);
      pitch.setReducedMotion(isReducedMotion());
      pitch.setScene({framing: state.framing, mode: state.mode});
      pitch.setEpisode(bundle);
      hideMessage();
      setTransportEnabled(true);
      setStep(step, {updateHash: false, initial: true, timestamp});
      state.drawn3d = null;
      if (state.view3d) void show3d(true);
    } catch (error) {
      if (token !== state.token) return;
      showMessage(`Episode could not be loaded: ${error.message}`, () => loadEpisode(matchId, episodeId, step, timestamp));
    }
  }

  // ---------- steps ----------
  /** Switch story step: stepper, pitch scene, playhead (Observe autoplays unless reduced motion), story and hash. */
  function setStep(step, {updateHash = true, initial = false, timestamp = null} = {}) {
    if (!state.bundle) return;
    step = PART_OF[step] || 'observe';
    if (window.speechSynthesis?.speaking) { window.speechSynthesis.cancel(); $('narrate').setAttribute('aria-pressed', 'false'); }
    const active = document.activeElement;
    state.step = step;
    const b = state.bundle, story = b.narrative[step];
    for (const button of document.querySelectorAll('#stepper [role=tab]')) {
      const selected = button.dataset.step === step;
      button.setAttribute('aria-selected', String(selected));
      button.tabIndex = selected ? 0 : -1;
      button.classList.toggle('done', STEPS.indexOf(button.dataset.step) < STEPS.indexOf(step));
    }
    $('storyBody').setAttribute('aria-labelledby', `tab-${step}`);
    const target = timestamp == null ? null : Math.max(b.window.start_ms, Math.min(b.window.end_ms, timestamp));
    const focus = step === 'compare' ? comparisonSample(b)?.t ?? story.focus_t : story.focus_t;
    pitch.setScene({step, focusT: target ?? focus});
    const reduced = isReducedMotion();
    if (target != null) {
      pause();
      seek(target);
    } else if (step === 'observe') {
      seek(reduced ? story.focus_t : story.play_from);
      if (!reduced) play();
    } else {
      pause();
      seek(focus);
    }
    renderStory();
    renderLegend();
    const idx = STEPS.indexOf(step);
    $('prevStep').disabled = idx === 0;
    updateEpisodeNav();
    canvas.setAttribute('aria-label', `${$('episodeHeadline').textContent}. ${STEP_LABEL[step]}: ${story.sentences.map(s => s.text).join(' ')}`);
    if (updateHash) navigate(studioHash(state.matchId, state.episodeId, step), {replace: true, silent: true});
    if (!initial && !active?.closest('#stepper')) {
      $('storyBody').focus({preventScroll: true});
      if (active?.closest('.story-foot') && matchMedia('(max-width: 1100px)').matches) {
        $('stepper').scrollIntoView({block: 'start'});
      }
    }
    kick();
  }

  /** One quiet line when the duel has no measured body pose; nothing otherwise. */
  function renderStatus(b) {
    $('episodeStatus').textContent = b.pose.status === 'unavailable' ? 'No measured body pose in this duel: tracking only.' : '';
  }

  /** Stage legend for the current step and layer mode; also syncs the layer buttons' aria-pressed. */
  function renderLegend() {
    const b = state.bundle, step = state.step;
    if (!b) return;
    const d = b.actors.defender?.short_name, c = b.actors.carrier?.short_name;
    const rows = [`<span><b>${escapeHtml(d)}</b> · Defender</span><span>${escapeHtml(c)} · Carrier</span>`];
    if (step === 'compare') {
      rows.push('<span>◆ Cover point</span>');
      if (state.mode !== 'pose') rows.push('<span class="key-xy">Tracking · 1 s</span>');
      if (state.mode !== 'xy') rows.push('<span class="key-body">With posture · 1 s</span>');
      rows.push('<span>Arrow · Torso</span><span>Dashed line · Head direction</span>');
    } else rows.push('<span>Trails · Last 2 s</span>');
    rows.push('<span>Dashed shirt · Extrapolated position</span>');
    $('stageLegend').innerHTML = rows.join('');
    for (const button of document.querySelectorAll('#layerMode button')) button.setAttribute('aria-pressed', String(button.dataset.mode === state.mode));
  }

  /** Story sentences as a list with evidence-level chips; the first is the lead unless leadFirst is false. */
  function sentenceList(sentences, leadFirst = true) {
    return `<ul class="sentences">${sentences.map((s, i) => `<li class="${leadFirst && i === 0 ? 'lead' : ''}">${chip(s.level)}<span>${escapeHtml(s.text)}</span></li>`).join('')}</ul>`;
  }

  /** Seekable episode moments in time order. Outcomes beyond the window remain in the narrative. */
  function keyMoments(b) {
    const km = b.key_moments, items = [];
    if (km.pass) items.push([km.pass.end_t, 'Pass played']);
    items.push([km.anchor, 'Engagement starts', 'key']);
    if (km.reception != null) items.push([km.reception, 'Pass received']);
    if (km.peak_orientation != null) items.push([km.peak_orientation, 'Largest modelled pose effect', 'peak']);
    if (km.outcome != null) {
      const label = b.next_action?.carrier_possession?.end_type === 'shot' ? 'Shot' : 'Possession ends';
      items.push([km.outcome, label, 'key']);
    }
    return items.filter(([t]) => t != null && t >= b.window.start_ms && t <= b.window.end_ms)
      .sort((a, z) => a[0] - z[0]);
  }

  /** Render the current step's story panel and its charts (options in Understand, cover time in Compare). */
  function renderStory() {
    const b = state.bundle, step = state.step, story = b.narrative[step];
    const brief = coachStory(b, step === 'compare' ? focalAt(b.focal, state.t) : null);
    const titles = {observe: 'How did the press unfold?', compare: 'What changes on the turn?',
      evidence: 'How reliable is this read?'};
    let html = `<h2>${titles[step]}</h2>`;
    state.charts = {};
    if (step === 'observe') {
      html += `<div class="play-read sentences"><strong>At the press</strong><p>${escapeHtml(brief.play)}</p>
        <strong>Next action</strong><p>${escapeHtml(brief.result)}</p></div>
        <h3>Could the carrier play out?</h3><div class="story-chart" id="optionsChart"></div>
        <p class="chart-caption">The model counts available passes every half-second. Select a point to watch it.</p>
        <details><summary>Event detail and model context</summary>${sentenceList(story.sentences, false)}
        ${sentenceList(b.narrative.understand.sentences, false)}</details>`;
    } else if (step === 'compare') {
      if (b.pose.status === 'unavailable') {
        html += '<p class="callout neutral">No measured pose in this duel. Only the tracking estimate is available.</p>';
      }
      html += `<div class="play-read sentences"><p id="coverRead">${escapeHtml(brief.cover)}</p><p id="turnRead">${escapeHtml(brief.turn)}</p></div>
        <div id="liveCompare"></div><p class="coach-scan" id="scanRead">${escapeHtml(brief.scan)}</p>
        <div class="story-chart" id="coverChart"></div><p class="chart-caption">Estimated seconds to cover.
        Gaps indicate missing estimates. Select a point to jump there.</p>
        <button class="btn btn-small" type="button" id="replayMorph">Replay the transition</button>
        <p class="chart-caption">One duel illustrates the model. It is not evidence that pose improves prediction.</p>
        <details><summary>Model detail and limitations</summary>
        ${sentenceList(story.sentences.filter(x => x.level !== 'status'), false)}
        ${sentenceList(b.narrative.explain.sentences.filter(x => x.level !== 'status'), false)}
        <ul>${b.limitations.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul></details>`;
    } else {
      html += sentenceList(story.sentences, false) + evidenceTable(b) + evidenceActions(b)
        + '<p class="kbd-hint"><kbd>Space</kbd> play or pause, <kbd>←</kbd> <kbd>→</kbd> 0.1 s (<kbd>Shift</kbd> 1 s), <kbd>1</kbd>–<kbd>3</kbd> parts, <kbd>J</kbd> <kbd>K</kbd> duels</p>';
    }
    $('storyBody').innerHTML = html;
    $('storyBody').scrollTop = 0;
    const range = {start: b.window.start_ms, end: b.window.end_ms, onSeek: t => { pause(); seek(t); kick(); }};
    if (step === 'observe') state.charts.options = optionsChart(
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
    updateLive();
  }

  /** Evidence table of source, pose and model lineage (versions, held-out coverage, case rule) plus raw parameters. */
  function evidenceTable(b) {
    const q = b.quality, h = q.reach_xy_held_out, v = b.model.versions, p = b.model.params;
    const simulated = window.posePackage?.demo;
    const rows = [
      ['Positions and ball', `${chip('observed', 'Source')} ${simulated ? 'Simulated' : 'SkillCorner'} tracking, 10 Hz, ${b.frames.length} frames in [${clockLabel(b.window.start_ms)}, ${clockLabel(b.window.end_ms)}] ${b.period_label}; defender detected in ${fmt((q.defender_detected_share ?? 0) * 100, 0)}% of frames.`],
      ['Events', `${chip('observed', 'Source')} Dynamic Events ${b.events.map(e => `<code>${escapeHtml(e.event_id)}</code>`).join(' ')}; engagement <code>${escapeHtml(b.event_id)}</code>.`],
      ['Body pose', `${chip('estimated', 'Pose')} ${{sample: simulated ? 'Simulated pose' : 'Official one-phase sample', full: 'Full match pose archive', none_in_window: 'No pose rows in this window'}[q.pose_source] || escapeHtml(q.pose_source)}; 25 Hz observations joined to each 10 Hz frame within ±${q.pose_tolerance_ms} ms, never interpolated. Resolved facing in ${fmt((q.facing_resolved_share ?? 0) * 100, 0)}% of frames; median worst core-joint p90 ${fmt(q.median_worst_core_error_cm, 1, ' cm')}.`],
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
    const context = new URLSearchParams({match: b.match_id, clock, player: b.actors.defender?.player_id ?? '',
      from: `${b.match_id}/${b.episode_id}`, at: `${clockLabel(state.t)} ${b.period_label}`,
      t: Math.round(state.t), step: state.step});
    return `#/lab/${section}?${context}`;
  }

  /** Evidence-step actions: pose inspector, Research Lab and source-reader links, and the episode JSON. */
  function evidenceActions(b) {
    return `<div class="evidence-actions">
      <button class="btn btn-small" type="button" data-action="pose">Inspect measured 3D pose</button>
      <a class="btn btn-small" href="${labHref('replay')}" data-lab-link="replay">Open in Research Lab</a>
      <a class="btn btn-small" href="${labHref('tracking')}" data-lab-link="tracking">Inspect tracking data</a>
      <a class="btn btn-small" href="${labHref('events')}" data-lab-link="events">Browse match events</a>
      ${window.posePackage ? '' : `<a class="btn btn-small" href="/api/matches/${b.match_id}/episodes/${encodeURIComponent(b.episode_id)}" target="_blank" rel="noopener">Episode JSON</a>`}
    </div>`;
  }

  /** Move chart cursors to the playhead and refresh the live tracking-vs-orientation cover-time values, if shown. */
  function updateLive() {
    const b = state.bundle;
    if (!b) return;
    state.charts.cover?.update(state.t);
    state.charts.options?.update(state.t);
    const box = $('liveCompare');
    if (box) {
      const f = focalAt(b.focal, state.t) || {};
      const raw = b.focal[floorIndex(b.focal, state.t)] || {};
      const brief = coachStory(b, raw);
      $('coverRead').textContent = brief.cover;
      $('turnRead').textContent = brief.turn;
      $('scanRead').textContent = brief.scan;
      const xy = raw.t_xy_s, ps = raw.t_pose_s, drd = raw.drd_s;
      const at = `<small>At ${clockLabel(raw.t)} ${b.period_label}</small>`;
      const reason = f.facing?.status === 'missing' || !f.facing ? 'no measured pose at this frame' : 'facing unresolved at this frame';
      box.innerHTML = `<div class="versus">
        <div class="metric xy"><small>Tracking only</small><strong>${fmt(xy, 2, ' s')}</strong><small>to the cover point</small></div>
        <div class="metric pose ${ps == null ? 'unavailable' : ''}"><small>With body orientation</small><strong>${ps == null ? 'not available' : fmt(ps, 2, ' s')}</strong><small>${ps == null ? escapeHtml(reason) : `torso ${fmt(raw.facing_offset_deg, 0, '°')} from that direction`}</small></div>
        <div class="metric delta"><div><b>Modelled difference</b>${at}</div><strong style="color:${drd > 0 ? 'var(--pose)' : 'var(--text)'}">${drd == null ? '—' : `${drd > 0 ? '+' : ''}${fmt(drd, 2, ' s')}`}</strong></div>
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
    draw3d();
    if (state.visible && (state.playing || pitch.animating(now))) frameRequest = requestAnimationFrame(loop);
    else updateTimeline();
  }

  // ---------- 3D ----------
  /**
   * The duel in 3D: the Match page's scene, fed with the tracking and measured pose of the duel window and
   * driven by this page's clock. Built on first use; without WebGL the switch stays on 2D.
   */
  async function show3d(on) {
    const b = state.bundle;
    for (const button of document.querySelectorAll('#duelView button')) {
      button.setAttribute('aria-pressed', String((button.dataset.duelView === '3d') === on));
    }
    $('duel3d').hidden = !on;
    canvas.hidden = on;
    state.view3d = on;
    if (!on || !b) return;
    try {
      const {Match3D} = await import('./match3d.js');
      state.scene3d ??= new Match3D($('duel3d'), () => {});
      if (!state.scene3d.renderer) throw new Error('3D is not available in this browser');
      const item = state.episodes.find(e => e.episode_id === b.episode_id);
      const offset = (item?.anchor_clock_ms ?? 0) - (item?.anchor_timestamp_ms ?? 0);
      const key = `${b.match_id}:${b.episode_id}`;
      if (state.frames3d?.key !== key) {
        const [meta, segment] = await Promise.all([api.meta(b.match_id), api.segment(b.match_id,
          b.window.start_ms + offset, b.window.end_ms - b.window.start_ms + 400)]);
        state.frames3d = {key, meta, offset, frames: segment.frames};
      }
      state.scene3d.resize();
      draw3d();
    } catch (error) {
      announceFailure(`The 3D view could not open: ${error.message}. Showing 2D.`);
      void show3d(false);
    }
  }
  /** Draw the 3D frame at the duel clock. */
  function draw3d() {
    const data = state.frames3d, scene = state.scene3d;
    if (!state.view3d || !data || !scene || !state.bundle) return;
    const index = frameAt(data.frames, state.t + data.offset);
    if (index < 0) return;
    const frame = data.frames[index];
    if (state.drawn3d === clockOf(frame)) return;
    state.drawn3d = clockOf(frame);
    scene.update({meta: data.meta, frame, selectedId: state.bundle.actors.defender?.player_id, view: '3d',
      immersive: true, camera: 'chase', labels: true});
  }
  /** Say why 3D is unavailable without leaving the page. */
  function announceFailure(text) {
    $('episodeStatus').textContent = text;
  }

  // ---------- timeline ----------
  /** Timeline for an episode: pose-facing band, key-moment markers and slider ARIA bounds. */
  function renderTimeline(b) {
    const {start_ms: s, end_ms: e} = b.window;
    /** Window span in ms (at least 1) and pct(t): time t as a percentage of the window. */
    const span = Math.max(1, e - s), pct = t => ((t - s) / span) * 100;
    $('timelineBand').style.background = poseBandGradient(b.focal, s, e);
    $('timelineBand').title = 'Violet: measured, resolved torso facing for the focal defender';
    const marks = keyMoments(b);
    $('timelineMarkers').innerHTML = marks.map(([t, label, cls = '']) =>
      `<span class="tl-marker ${cls}" style="left:${pct(t)}%" title="${escapeHtml(label)}"><i></i></span>`).join('');
    $('momentStrip').innerHTML = `<span class="moment-caption-label">Jump to</span>${marks.map(([t, label, cls = '']) =>
      `<button class="moment-jump ${cls}" type="button" data-seek="${t}">${escapeHtml(label)}<small>${clockLabel(t)}</small></button>`).join('')}`;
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
    for (const button of $('momentStrip').querySelectorAll('[data-seek]')) {
      if (Number(button.dataset.seek) === Math.round(state.t)) button.setAttribute('aria-current', 'time');
      else button.removeAttribute('aria-current');
    }
    $('openMomentInLab').href = labHref('replay');
    $('openMomentInArena').href = arenaHash({
      match: b.match_id, period: b.period, t: Math.round(state.t / 100) * 100, player: b.actors.defender?.player_id,
      camera: 'chase',
    });
    $('openMomentInTwin').href = twinHash('twin', {
      match: b.match_id, period: b.period, t: Math.round(state.t), player: b.actors.defender?.player_id,
      target: b.actors.carrier?.player_id, from: b.episode_id, step: state.step,
    });
    for (const link of document.querySelectorAll('#storyBody [data-lab-link]')) link.href = labHref(link.dataset.labLink);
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
    for (const id of ['studioPlay', 'studioBack', 'studioForward', 'nextStep', 'prevStep',
      'shareMoment', 'studioSpeed', 'frameToggle']) $(id).disabled = !on;
    for (const button of document.querySelectorAll('#stepper button')) button.disabled = !on;
    $('studioTimeline').tabIndex = on ? 0 : -1;
    $('studioTimeline').setAttribute('aria-disabled', String(!on));
    $('momentStrip').hidden = !on;
    $('openMomentInLab').hidden = !on;
    $('openMomentInTwin').hidden = !on;
    $('openMomentInArena').hidden = !on;
    $('stageTools').hidden = !on;
    $('stageLegend').hidden = !on;
    if (!on) for (const id of ['prevEpisode', 'nextEpisode']) $(id).disabled = true;
  }

  // ---------- episode navigation ----------
  /** Adjacent episodes in the match, using the active filter when it includes the current episode. */
  function neighbours() {
    const pool = filterEpisodes(state.episodes, state.filter || 'all');
    const includesCurrent = pool.some(e => e.episode_id === state.episodeId);
    const items = includesCurrent ? pool : state.episodes;
    return {items, index: items.findIndex(e => e.episode_id === state.episodeId)};
  }
  /** Enable the previous/next episode buttons from the position in the filtered list. */
  function updateEpisodeNav() {
    const {items, index} = neighbours();
    $('prevEpisode').disabled = index <= 0;
    $('nextEpisode').disabled = index < 0 || index >= items.length - 1;
    const next = STEPS[STEPS.indexOf(state.step) + 1];
    $('nextStep').textContent = next ? `Next: ${STEP_LABEL[next]}` : $('nextEpisode').disabled ? 'Browse episodes' : 'Next episode';
  }
  /** Navigate to the episode delta places away in the filtered list, if there is one. */
  function stepEpisode(delta) {
    const {items, index} = neighbours();
    const target = index >= 0 ? items[index + delta] : null;
    if (target) navigate(studioHash(state.matchId, target.episode_id));
  }

  /** Fill the episode picker's controls from the current state, render the list and open the dialog. */
  async function openPicker() {
    const dialog = $('episodePicker');
    if (!dialog.open) dialog.showModal();
    $('pickerMatch').replaceChildren();
    $('pickerSearch').value = '';
    $('pickerFilter').value = state.filter || 'all';
    pickerPage = 0;
    const token = ++pickerRequest;
    showPickerStatus('Loading matches…');
    try {
      const all = await matches();
      if (token !== pickerRequest || !dialog.open) return;
      if (!all.length) return showPickerStatus('Run the data pipeline to browse match episodes.');
      $('pickerMatch').innerHTML = all.map(m => `<option value="${m.match_id}">${escapeHtml(`${m.home_team_name} v ${m.away_team_name}`)}</option>`).join('');
      if (all.some(m => m.match_id === state.matchId)) $('pickerMatch').value = String(state.matchId);
      await renderPicker();
    } catch (error) {
      if (token === pickerRequest) showPickerStatus(`Matches could not load. ${error.message}`, openPicker);
    }
  }
  /** Clear old rows and display the current picker request status and optional retry. */
  function showPickerStatus(message, retry = null) {
    $('pickerCount').textContent = message;
    $('pickerList').replaceChildren();
    $('pickerPagination').hidden = true;
    if (!retry) return;
    $('pickerList').innerHTML = '<li><button type="button" class="btn" id="pickerRetry">Retry</button></li>';
    $('pickerRetry').addEventListener('click', retry);
  }
  /** Render a page for the current match and filters, ignoring responses for superseded choices. */
  async function renderPicker({focusList = false} = {}) {
    const matchId = Number($('pickerMatch').value);
    if (!matchId) return;
    const token = ++pickerRequest;
    let list;
    try {
      showPickerStatus('Loading episodes…');
      list = await listing(matchId);
    } catch (error) {
      if (token === pickerRequest) showPickerStatus(`Episodes could not load. ${error.message}`, () => renderPicker());
      return;
    }
    if (token !== pickerRequest || !$('episodePicker').open) return;
    if (list.status !== 'available') return showPickerStatus('Episodes are unavailable for this match.');
    const items = filterEpisodes(list.episodes || [], $('pickerFilter').value, $('pickerSearch').value);
    if (!items.length) return showPickerStatus('No episodes match these filters. Try a different name or filter.');
    const start = pickerPage * PICKER_PAGE_SIZE, end = Math.min(start + PICKER_PAGE_SIZE, items.length);
    $('pickerCount').textContent = `${start + 1}–${end} of ${items.length} matching episodes`;
    $('pickerList').innerHTML = items.slice(start, end).map(e => {
      const current = e.episode_id === state.episodeId && matchId === state.matchId;
      const status = e.pose.status === 'case_eligible' ? chip('estimated', 'Case study')
        : e.pose.status === 'inspectable' ? '<span class="chip chip-inspection">Inspection only</span>'
          : chip('status', 'XY only');
      return `<li><button type="button" data-episode="${escapeHtml(e.episode_id)}" ${current ? 'aria-current="true"' : ''}>
        <span class="t">${escapeHtml(e.clock)} ${escapeHtml(e.period_label)}</span>
        <span>${escapeHtml(`${e.defender?.short_name || 'Defender'} → ${e.carrier?.short_name || 'Carrier'}`)}<small>${escapeHtml((e.subtype || 'engagement').replace(/_/g, ' '))}${e.distance_m != null ? ` · ${e.distance_m.toFixed(1)} m` : ''}${e.outcome?.lead_to_shot ? ' · led to a shot' : ''}</small></span>
        ${status}</button></li>`;
    }).join('');
    $('pickerPagination').hidden = items.length <= PICKER_PAGE_SIZE;
    $('pickerPrev').disabled = start === 0;
    $('pickerNext').disabled = end === items.length;
    if (focusList) $('pickerList').querySelector('button').focus();
  }

  /** Open the share dialog at the paused time and offer the link as selectable text. */
  function shareMoment() {
    pause();
    const hash = studioHash(state.matchId, state.episodeId, state.step, state.t);
    $('momentLink').value = new URL(hash, location.href).href;
    $('shareContext').textContent = `${STEP_LABEL[state.step]} · ${clockLabel(state.t)} ${state.bundle.period_label}`;
    $('shareStatus').textContent = '';
    $('shareSheet').showModal();
    $('momentLink').select();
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
  $('narrate').hidden = !('speechSynthesis' in window);
  $('narrate').addEventListener('click', narrate);
  $('duelView').addEventListener('click', event => {
    const button = event.target.closest('[data-duel-view]');
    if (button) { state.drawn3d = null; void show3d(button.dataset.duelView === '3d'); }
  });
  $('nextStep').addEventListener('click', () => {
    const i = STEPS.indexOf(state.step);
    if (i < STEPS.length - 1) setStep(STEPS[i + 1]);
    else if ($('nextEpisode').disabled) void openPicker();
    else stepEpisode(1);
  });
  $('studioPlay').addEventListener('click', () => (state.playing ? pause() : play()));
  $('studioBack').addEventListener('click', () => { pause(); seek(state.t - 100); kick(); });
  $('studioForward').addEventListener('click', () => { pause(); seek(state.t + 100); kick(); });
  $('studioSpeed').addEventListener('change', e => { state.speed = Number(e.target.value); });
  $('prevEpisode').addEventListener('click', () => void stepEpisode(-1));
  $('nextEpisode').addEventListener('click', () => void stepEpisode(1));
  $('episodePickerButton').addEventListener('click', () => void openPicker());
  for (const id of ['pickerMatch', 'pickerFilter', 'pickerSearch']) {
    $(id).addEventListener(id === 'pickerSearch' ? 'input' : 'change', () => { pickerPage = 0; void renderPicker(); });
  }
  $('pickerPrev').addEventListener('click', () => { pickerPage -= 1; void renderPicker({focusList: true}); });
  $('pickerNext').addEventListener('click', () => { pickerPage += 1; void renderPicker({focusList: true}); });
  $('pickerList').addEventListener('click', event => {
    const button = event.target.closest('[data-episode]');
    if (!button) return;
    const matchId = Number($('pickerMatch').value);
    state.filter = $('pickerFilter').value;
    state.filterMatch = matchId;
    $('episodePicker').close();
    navigate(studioHash(matchId, button.dataset.episode));
    if (state.matchId === matchId) updateEpisodeNav();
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
  /** Hold the current playhead while inspecting the pose. */
  function openInspector() { pause(); $('poseInspector').showModal(); void drawInspector(); }
  $('storyBody').addEventListener('click', event => {
    if (event.target.closest('[data-action=pose]')) openInspector();
  });
  $('momentStrip').addEventListener('click', event => {
    const marker = event.target.closest('[data-seek]');
    if (marker) { pause(); seek(Number(marker.dataset.seek)); kick(); }
  });
  $('shareMoment').addEventListener('click', shareMoment);
  $('copyMoment').addEventListener('click', async () => {
    const field = $('momentLink');
    try {
      await navigator.clipboard.writeText(field.value);
      $('shareStatus').textContent = 'Link copied.';
    } catch (_) {
      field.select();
      $('shareStatus').textContent = 'Use your device’s copy command to copy the selected link.';
    }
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
    if (!state.bundle) return;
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
    } else if (/^[1-3]$/.test(event.key)) setStep(STEPS[Number(event.key) - 1]);
    else if (event.key === 'j' || event.key === 'J') void stepEpisode(-1);
    else if (event.key === 'k' || event.key === 'K') void stepEpisode(1);
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
  setTransportEnabled(false);

  return {
    open, close,
    /** Apply the reduced-motion preference to the pitch, pausing playback when it is on. */
    setReducedMotion(value) { pitch.setReducedMotion(value); if (value) pause(); kick(); },
    redraw: kick,
    /** The Studio's internal state object. */
    get state() { return state; },
  };
}
