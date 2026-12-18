import {api} from './api.js';
import {PitchRenderer, drawSpaceProxy} from './pitch.js';
import {drawPose, drawOrientation, setPoseView} from './pose.js';
import {drawTimeline} from './charts.js';
import {PlaybackController, clockOf} from './playback.js';
import {setupPanels, setDashboardView} from './panels.js';
import {playerName, teamLogo} from './identity.js';
import {setupAnalysis} from './analysis.js';
import {matchesPlayer, reviewPlayers, escapeHtml, clockToMatch, periodLabel, parseSeekTime} from './workspace.js';
import {arenaHash} from './router.js';

/** Element with the given id. */
const $ = id => document.getElementById(id);
const state = {
  matches: [],
  meta: null,
  matchId: null,
  teamId: null,
  selectedId: null,
  currentFrame: null,
  currentMs: 0,
  lastTick: performance.now(),
  view: '3d',
  matchLayer: 'tracking',
  poseView: '3d',
  playerSnapshot: null,
  timeline: null,
  context: null,
  performanceReview: null,
  // Set as frames arrive; undefined until then (String() and Number() reads below rely on it).
  currentPeriod: undefined,
  poseTimeMs: undefined,
  _lastRefresh: undefined
};
const pitch=new PitchRenderer($('pitchCanvas'),selectPlayer);
// Research Lab integration (docs/user-guide.md): main.js imports this module lazily and calls labOpen/labClose.
let booted = false, pendingFocus = null;
/** Whether the legacy workspace (#labLegacy) is showing; true when that element is absent. */
const workspaceVisible = () => !$('labLegacy')?.hidden;
/** Lab entry: switch the dashboard view, apply a match/clock/player focus (queued until boot), then fire resize. */
export async function labOpen({view = 'workspace', focus = null} = {}) {
  setDashboardView(view);
  if (focus) {
    if (!booted) pendingFocus = focus;
    else await applyFocus(focus);
  }
  window.dispatchEvent(new Event('resize'));
}
/** Lab exit hook: pauses playback. */
export function labClose() { playback.pause(); }
/** Load the focus match if known and different, select the player if on its roster, then seek to the clock. */
async function applyFocus({match = null, clock = null, player = null} = {}) {
  if (match && match !== state.matchId && state.matches.some(m => m.match_id === match)) {
    $('matchSelect').value = String(match);
    await loadMatch(match);
  }
  if (player && playerById(player)) await selectPlayer(player);
  if (clock != null && Number.isFinite(clock)) await seekTo(clock);
}
let matchRequest = 0, selectionVersion = 0, refreshing = false, lastSnapshotKey = '', lastTimelineMs = -Infinity;
const playback = new PlaybackController({
  load: api.segment,
  windowMs: 15000,
  cacheSize: 6,
  onTime: time => {
    $('timelineSlider').value = time;
    const label = clockLabel(time);
    if (document.activeElement !== $('seekTime')) $('seekTime').value = label;
    $('timelineSlider').setAttribute('aria-valuetext', label);
    $('playbackTime').textContent = `${label} / ${fmtTime(state.meta?.max_timestamp_ms)}`;
  },
  onFrame: (frame, time) => {
    // Pose is indexed by (period, match-clock ms); keep the sub-frame offset of the playback clock.
    const poseTime = Math.floor((Number(frame.timestamp_ms) + (time - clockOf(frame))) / 40) * 40;
    if (state.currentFrame !== frame || state.poseTimeMs !== poseTime) {
      state.poseTimeMs = poseTime;
      setFrame(frame);
    }
  },
  onStatus: controller => {
    const icon = controller.playing ? 'pause' : 'play';
    if ($('playButton').dataset.icon !== icon) {
      $('playButton').dataset.icon = icon;
      $('playButton').innerHTML = `<i data-lucide="${icon}"></i>`;
      window.lucide.createIcons();
    }
    $('playButton').setAttribute('aria-label', controller.playing ? 'Pause' : 'Play');
    $('playButton').title = controller.loading ? 'Loading tracking window' : controller.playing ? 'Pause' : 'Play';
    $('playButton').disabled = false;
    $('matchPanel').setAttribute('aria-busy', String(controller.loading));
    $('reloadSegment').disabled = controller.loading;
    if (controller.loading) $('frameInfo').textContent = 'Loading tracking window...';
  },
  onError: error => { $('frameInfo').textContent = error.message; },
});

/** Playback clock -> "mm:ss" match time, "NH " prefix after period 1; mm:ss of the raw clock outside every period. */
function clockLabel(clock) {
  const m = clockToMatch(clock, state.meta?.periods || []);
  if (!m) return fmtTime(clock);
  return `${m.period > 1 ? `${m.period}H ` : ''}${fmtTime(m.timestamp_ms)}`
}
/** Milliseconds -> zero-padded "mm:ss" (negatives clamp to 0); "—" when null. */
function fmtTime(ms) {
  if (ms == null) return '—';
  const s = Math.max(0, Math.floor(ms / 1000)), m = Math.floor(s / 60);
  return `${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
/** Number with d decimals plus suffix; "—" when null or not numeric. */
function fmt(v, d = 1, suffix = '') {
  return v == null || Number.isNaN(Number(v)) ? '—' : `${Number(v).toFixed(d)}${suffix}`
}
/** Swap a failed image to its data-fallback once; for capture-phase error listeners, as error events do not bubble. */
function swapBadge(event) {
  const image = event.target, spare = image instanceof HTMLImageElement ? image.dataset.fallback : null;
  if (spare && image.src !== location.origin + spare) image.src = spare;
}
/** Arm an image's onerror to swap to the fallback path, then optionally to a second backup; does not set src. */
function fallbackImage(img, path, backup = null) {
  img.onerror = () => {
    img.onerror = backup ? () => {
      img.onerror = null;
      img.src = backup
    } : null;
    img.src = path
  }
}
/** URL of an optional, gitignored player photo (<player_id>.webp); UI-only, callers supply fallbacks. */
function playerAsset(teamId, playerId) {
  return `/assets/teams/${teamId}/players/${playerId}.webp`
}
/** Player from the current match metadata by id (numeric comparison); undefined when not found. */
function playerById(id) {
  return state.meta?.players.find(p => Number(p.player_id) === Number(id))
}
/** Team from the current match metadata by id (numeric comparison); undefined when not found. */
function teamById(id) {
  return state.meta?.teams.find(t => Number(t.team_id) === Number(id))
}

/** Start-up: health check, fill the match selector, load the first match, start the loop, apply a queued focus. */
async function boot() {
  try {
    $('bootMessage').textContent = 'Checking local service…';
    await api.health();
    $('bootMessage').textContent = 'Loading processed matches…';
    state.matches = await api.matches();
    if (!state.matches.length) throw new Error('No processed matches found. Run RUN_DEFENSIVE_TWIN.bat.');
    const sel = $('matchSelect');
    sel.innerHTML = state.matches.map(m => `<option value="${m.match_id}">${m.match_id} — ${m.home_team_name} vs ${m.away_team_name}</option>`).join('');
    const preferred = state.matches.find(m => m.match_id === pendingFocus?.match) || state.matches[0];
    sel.value = String(preferred.match_id);
    sel.addEventListener('change', () => loadMatch(Number(sel.value)));
    await loadMatch(Number(sel.value));
    $('bootOverlay').style.display = 'none';
    booted = true;
    requestAnimationFrame(loop);
    if (pendingFocus) {
      const focus = pendingFocus;
      pendingFocus = null;
      await applyFocus(focus)
    }
  } catch (err) {
    console.error(err);
    $('bootMessage').textContent = `Cannot start: ${err.message}`;
    document.querySelector('.spinner').style.display = 'none'
  }
}

/** Load match metadata, reset match UI and playback, seek to the first pose clock; superseded requests stop early. */
async function loadMatch(matchId) {
  const request = ++matchRequest;
  selectionVersion++;
  playback.reset(matchId, 0, 0);
  $('matchSelect').disabled = true;
  try {
    const meta = await api.meta(matchId);
    if (request !== matchRequest) return;
    Object.assign(state, {matchId, meta, currentFrame: null, playerSnapshot: null, timeline: null, context: null});
    lastSnapshotKey = '';
    lastTimelineMs = -Infinity;
    pitch.setMeta(meta);
    pitch.setFrame(null);
    pitch.setSelectedSnapshot(null);
    pitch.setLayer(state.matchLayer);
    const poseSource = meta.pose_source?.status;
    const poseNote = poseSource === 'full' ? '' : poseSource === 'sample' ? ' · pose: official one-phase sample only'
      : poseSource === 'unavailable' ? ' · pose: not available for this match' : '';
    $('sourceKind').textContent = window.posePackage?.demo ? 'Simulated match · fictional teams and movements'
      : `Source: SkillCorner OpenData · synthetic reconstruction, not video${poseNote}`;
    $('sourceKind').title = meta.pose_source?.detail || '';
    for (const side of ['home', 'away']) {
      $(`${side}Team`).textContent = meta[`${side}_team_name`];
      $(`${side}Score`).textContent = meta[`${side}_score`] ?? 0;
      $(`${side}Acronym`).textContent = teamById(meta[`${side}_team_id`])?.acronym || side.toUpperCase();
      const logo = $(`${side}Logo`);
      fallbackImage(logo, '/assets/common/fallback-team.svg');
      logo.src = teamLogo(meta[`${side}_team_id`]);
    }
    state.teamId = Number(meta.home_team_id);
    state.selectedId = chooseInitialPlayer();
    $('playerSearch').value = '';
    $('reviewSearch').value = '';
    $('reviewTeam').replaceChildren(
      new Option('Both teams', ''),
      ...meta.teams.map(team => new Option(team.name || team.short_name, team.team_id))
    );
    buildTeamFilter();
    buildRoster();
    pitch.setSelected(state.selectedId);
    state.currentMs = Number(meta.min_timestamp_ms || 0);
    state.currentPeriod = meta.periods?.[0]?.period ?? null;
    state.performanceReview = null;
    renderPerformanceReview(null);
    const minClock = Number(meta.min_clock_ms ?? meta.min_timestamp_ms ?? 0);
    playback.reset(matchId, minClock, Number(meta.max_clock_ms ?? meta.max_timestamp_ms ?? 0));
    await playback.seek(Number(meta.first_pose_clock_ms ?? minClock));
    if (request !== matchRequest) return;
    await refreshSelected(true);
    void loadPerformanceReview();
    updateMatchUI();
    window.dispatchEvent(new CustomEvent('matchchange', {detail: matchId}));
  } catch (error) {
    $('frameInfo').textContent = `Match unavailable: ${error.message}`;
    throw error;
  } finally {
    if (request === matchRequest) $('matchSelect').disabled = false;
  }
}

/** Fill the team selector from match metadata; changing it selects that team's initial player. */
function buildTeamFilter() {
  const sel = $('teamFilter');
  sel.innerHTML = state.meta.teams.map(t => `<option value="${t.team_id}">${t.name || t.short_name}</option>`).join('');
  sel.value = String(state.teamId);
  // Two badge buttons stand in for the menu, like the team sections of the match page.
  let toggle = $('teamToggle');
  if (!toggle) {
    toggle = document.createElement('div');
    toggle.id = 'teamToggle';
    toggle.className = 'team-toggle';
    toggle.setAttribute('role', 'group');
    toggle.setAttribute('aria-label', 'Team');
    sel.after(toggle);
    sel.classList.add('visually-hidden');
    // A missing badge falls back to the neutral one; error events do not bubble, so listen while capturing.
    toggle.addEventListener('error', swapBadge, true);
    toggle.addEventListener('click', event => {
      const button = event.target.closest('[data-team]');
      if (!button) return;
      sel.value = button.dataset.team;
      sel.dispatchEvent(new Event('change'));
    });
  }
  toggle.innerHTML = [...state.meta.teams].sort((a, b) => Number(b.side === 'home') - Number(a.side === 'home'))
    .map(t => `<button type="button" data-team="${t.team_id}"
    aria-pressed="${Number(t.team_id) === state.teamId}"><img class="badge" src="${teamLogo(t.team_id)}"
    alt="" width="22" height="22" data-fallback="/assets/common/fallback-team.svg">${escapeHtml(t.short_name || t.name)}</button>`).join('');
  sel.onchange = () => {
    state.teamId = Number(sel.value);
    for (const button of $('teamToggle').querySelectorAll('[data-team]')) {
      button.setAttribute('aria-pressed', String(Number(button.dataset.team) === state.teamId));
    }
    const playerId = chooseInitialPlayer();
    if (playerId != null) void selectPlayer(playerId);
  }
}
/** Id of the current team's first player whose position contains "back", else its first player; null when none. */
function chooseInitialPlayer() {
  const candidates = state.meta.players.filter(p => Number(p.team_id) === state.teamId);
  const choice = candidates.find(p => /back/i.test(p.position_name || '')) || candidates[0];
  return choice ? Number(choice.player_id) : null;
}
/** Render the current team's roster filtered by the search box, with click-to-select rows. */
function buildRoster() {
  if (!state.meta) return;
  const players = state.meta.players.filter(p => Number(p.team_id) === state.teamId);
  const visible = players.filter(p => matchesPlayer(p, $('playerSearch').value));
  $('rosterCount').textContent = `${visible.length} / ${players.length}`;
  $('playerList').innerHTML = visible.map(p => {
    const active = Number(p.player_id) === state.selectedId;
    const role = (p.position_name || p.position_group || '').split(' ').map(word => word[0]).join('').slice(0, 3);
    return `<button type="button" class="player-row ${active ? 'active' : ''}" aria-pressed="${active}" data-player="${p.player_id}"><span class="number">${p.number ?? '-'}</span><span class="name">${escapeHtml(playerName(p))}</span><span title="${escapeHtml(p.position_name || p.position_group)}">${escapeHtml(role)}</span></button>`;
  }).join('') || '<p class="performance-empty">No matching players</p>';
  $('playerList').querySelectorAll('.player-row').forEach(row => row.addEventListener('click', () => selectPlayer(Number(row.dataset.player))));
}
/** Select a player (switching team if needed), refresh roster, pitch and review highlights, then refetch details. */
async function selectPlayer(playerId) {
  selectionVersion++;
  state.selectedId = Number(playerId);
  state.timeline = null;
  state.playerSnapshot = null;
  pitch.setSelectedSnapshot(null);
  const p = playerById(playerId);
  if (p) state.teamId = Number(p.team_id);
  $('teamFilter').value = String(state.teamId);
  buildRoster();
  pitch.setSelected(playerId);
  if (state.performanceReview) renderPerformanceReview(state.performanceReview);
  syncBufferedPose();
  await refreshSelected(true)
}

/** Show a tracking frame: update state, pitch, space proxy, buffered pose and clock labels. */
function setFrame(frame) {
  state.currentFrame = frame;
  state.currentMs = Number(frame.timestamp_ms);
  state.currentPeriod = frame.period;
  pitch.setFrame({...frame, pose_timestamp_ms: state.poseTimeMs});
  syncBufferedPose();
  $('pitchCanvas').dataset.timestamp = String(frame.timestamp_ms);
  $('pitchCanvas').dataset.clock = String(clockOf(frame));
  $('pitchCanvas').dataset.poseTimestamp = String(state.poseTimeMs);
  if ($('spaceCanvas')) drawSpaceProxy($('spaceCanvas'), frame, state.meta);
  $('frameInfo').textContent = `Frame ${frame.frame ?? '—'} • ${frame.players?.length || 0} players`;
  $('matchClock').textContent = fmtTime(state.currentMs);
  $('periodLabel').textContent = periodLabel(frame.period);
}

/** Fetch the selected player's snapshot, plus timeline and context when forced or after 2 s; drops stale responses. */
async function refreshSelected(force=false) {
  if (!state.selectedId || !state.currentFrame || playback.loading) return;
  if (refreshing) { if (force) lastSnapshotKey = ''; return; }
  const matchId = state.matchId, playerId = state.selectedId, timestamp = state.currentMs, period = state.currentPeriod;
  const version = selectionVersion, request = matchRequest;
  const key = `${matchId}:${playerId}:${period}:${timestamp}`;
  if (!force && lastSnapshotKey === key) return;
  refreshing = true;
  /** True while neither the selection nor the match has changed since this request began. */
  const valid = () => version === selectionVersion && request === matchRequest;
  try {
    const snap = await api.playerSnapshot(matchId, playerId, timestamp, period);
    if (!valid()) return;
    lastSnapshotKey = key;
    state.playerSnapshot = snap;
    pitch.setSelectedSnapshot(snap);
    renderSelected(snap);
    if (force || !state.timeline || Math.abs(timestamp - lastTimelineMs) >= 2000) {
      const [timeline, context] = await Promise.all([
        api.playerTimeline(matchId, playerId, timestamp, 30000, period), api.context(matchId, timestamp, period),
      ]);
      if (!valid()) return;
      state.timeline = timeline;
      lastTimelineMs = timestamp;
      drawTimeline($('timelineChart'), timeline.points, state.currentMs, timeline.start_ms, timeline.end_ms);
      state.context = context;
      renderContext(context);
    }
  } catch (error) {
    if (valid()) $('frameInfo').textContent = `Player context unavailable: ${error.message}`;
  } finally { refreshing = false; }
}
/** Render the selected-player panel from a snapshot, overlaid with buffered pose at the pose time when available. */
function renderSelected(s) {
  if (state.currentFrame?.poseBuffer) {
    s = {
      ...s,
      ...state.currentFrame.poseBuffer.at(
        state.selectedId,
        state.currentFrame.period,
        state.poseTimeMs ?? state.currentMs
      )
    };
  }
  state.playerSnapshot = s;
  const p = s.player || {}, pose = s.pose || {}, facing = s.facing || {};
  $('selectedNumber').textContent = `#${p.number ?? '—'}`;
  $('selectedName').textContent = playerName(p);
  $('selectedRole').textContent = `${p.position_name || p.position_group || 'Unknown role'} • ${teamById(p.team_id)?.short_name || teamById(p.team_id)?.name || ''}`;
  const face = $('selectedFace'), asset = playerAsset(p.team_id, p.player_id);
  if (face.dataset.playerAsset !== asset) {
    face.dataset.playerAsset = asset;
    fallbackImage(face, '/assets/common/no-photo.png', '/assets/common/fallback-player.svg');
    face.src = asset;
    face.alt = playerName(p);
  }
  $('distanceBall').textContent = fmt(s.context?.distance_to_ball_m, 1);
  $('distanceOpponent').textContent = fmt(s.context?.distance_to_relevant_attacker_m ?? s.context?.distance_to_nearest_opponent_m, 1);
  $('speedValue').textContent = fmt(s.context?.speed_mps, 1);
  $('poseAge').textContent = s.pose_status === 'missing' || s.pose_age_ms == null ? 'No measured pose at this time'
    : s.pose_status === 'interpolated' ? 'Between measured samples' : `${s.pose_age_ms} ms from measured pose`;
  $('poseCanvas').dataset.sampleTimes = JSON.stringify(s.sample_times_ms || []);
  $('bodyAxis').textContent = fmt(facing.facing_deg ?? pose.body_axis_deg, 0, '°') + (
    facing.is_ambiguous && pose.body_axis_deg != null ? ' (±180°)' : ''
  );
  $('ballAngle').textContent = fmt(s.context?.orientation_to_ball_deg, 0, '°');
  $('poseConfidence').textContent = fmt(pose.pose_confidence, 0, '%');
  for (const [id, field, digits, suffix] of [
    ['leftKnee', 'left_knee_deg', 0, '°'], ['rightKnee', 'right_knee_deg', 0, '°'],
    ['leftHip', 'left_hip_deg', 0, '°'], ['rightHip', 'right_hip_deg', 0, '°'],
    ['trunkLean', 'trunk_lean_deg', 0, '°'], ['stanceWidth', 'stance_width_m', 2, ' m'],
  ]) $(id).textContent = fmt(pose[field], digits, suffix);
  drawPose($('poseCanvas'), s, state.poseView);
  drawPose($('miniPoseCanvas'), s, 'front', true);
  drawOrientation($('orientationCanvas'), s.facing, s.context);
  renderDRS(s.drs);
}
/** Render the EXPERIMENTAL DRS score, components and quality note; a partial score is shown only in parentheses. */
function renderDRS(drs) {
  // drs_v0_3: null score when a component is missing; the renormalized value is shown only as "partial".
  const score = drs?.score, partial = drs?.partial_score;
  $('drsScore').textContent = score != null ? Math.round(score) : partial != null ? `(${Math.round(partial)})` : '—';
  $('drsScore').title = score == null && partial != null ? `Partial score: missing ${drs.missing_components.join(', ').replace(/_/g, ' ')}` : '';
  $('scoreGauge').style.setProperty('--score', score ?? 0);
  const names = {positioning: 'Positioning', body_orientation: 'Body orientation', stance: 'Stance', movement_readiness: 'Movement readiness'};
  $('scoreComponents').innerHTML = Object.entries(names).map(([k, label]) => {
    const v = drs?.components?.[k];
    return `<div class="score-component"><span>${label}</span><span class="bar"><i style="width:${v ?? 0}%"></i></span><b>${v == null ? '—' : Math.round(v)}</b></div>`;
  }).join('');
  const q = drs?.quality || {};
  const facing = q.facing_status ? `facing ${q.facing_status.replace(/_/g, ' ')}` : 'no pose';
  const conf = q.orientation_confidence == null ? '' : `, orientation agreement ${Math.round(q.orientation_confidence)}%`;
  const context = drs?.drs_context;
  const contextText = context ? `; context variant ${context.score != null ? Math.round(context.score) : '—'} (adds SkillCorner pressure)` : '; context variant not computed';
  $('drsNote').textContent = `Score shown: ${drs?.drs_core?.version || drs?.version || 'DRS'} (EXPERIMENTAL)${contextText} - quality: ${facing}${conf}. A research heuristic, not a validated coaching grade; confidence is never weighted into the score.`;
}
/** Render the SkillCorner phase/event context panel and nearby event list; missing values show "—". */
function renderContext(ctx) {
  const events = ctx?.events || [], phase = ctx?.phases?.[0], nearest = events[0];
  /** Humanize a value (underscores to spaces, first letter capitalized); "—" when null or empty. */
  const label = value => value == null || value === ''
    ? '—'
    : String(value).replace(/_/g, ' ').replace(/^./, char => char.toUpperCase());
  $('currentEvent').textContent = label(nearest?.event_type || 'Tracking reconstruction');
  $('phaseText').textContent = label(phase?.in_possession_phase || phase?.out_of_possession_phase);
  $('pressureText').textContent = label(nearest?.pressure);
  $('epvText').textContent = nearest?.epv_total == null ? '—' : `${nearest.epv_total >= 0 ? '+' : ''}${Number(nearest.epv_total).toFixed(3)}`;
  $('ttiText').textContent = nearest?.time_to_impact ?? '—';
  $('passingText').textContent = label(nearest?.passing_option_ease);
  $('possessionText').textContent = label(nearest?.raw?.detail || 'Nearest normalized context');
  for (const id of ['phaseText', 'pressureText', 'epvText', 'ttiText', 'passingText']) {
    $(id).title = $(id).textContent === '—' ? 'Not available for this event' : $(id).textContent;
  }
  $('eventStream').innerHTML = events.length ? events.map((event, index) => `<button type="button" data-clock="${event.clock_ms ?? ''}" class="event-row ${index === 0 ? 'current' : ''}"><span>${fmtTime(event.timestamp_ms)}</span><span class="event-name">${escapeHtml(label(event.event_type || 'Event'))}</span><span class="detail">${escapeHtml(label(event.raw?.detail || event.pressure || event.passing_option_ease || 'SkillCorner contextual row'))}</span></button>`).join('')
    : `<div class="event-row"><span>${fmtTime(state.currentMs)}</span><span class="event-name">Tracking</span><span class="detail">No timestamp-normalized dynamic event at this moment</span></div>`;
}
/** Fetch and render the match performance review, ignoring the response if the match changed meanwhile. */
async function loadPerformanceReview() {
  const request = matchRequest, matchId = state.matchId;
  if (!$('performanceRows')) return;
  $('performanceRows').innerHTML = '<div class="performance-empty">Loading match review...</div>';
  try {
    const [review, body, ledger] = await Promise.all([api.performanceReview(matchId),
      api.bodyLoad(matchId).catch(() => null), api.liveMatch(matchId).catch(() => null)]);
    if (request !== matchRequest) return;
    state.performanceReview = review;
    state.bodyLoad = body;
    state.ledger = ledger;
    renderPerformanceReview(review);
  } catch (error) {
    if (request === matchRequest) $('performanceRows').textContent = `Review unavailable: ${error.message}`;
  }
}
/** Distance run by one team through the match, as a line (live_match_v1, 5 s steps); empty without the ledger. */
function progression(side) {
  const series = state.ledger?.distance_m, times = series?.clock_ms, values = series?.[side];
  if (!times?.length || !values?.length) return '';
  const last = values[values.length - 1] || 1, end = times[times.length - 1] || 1, start = times[0];
  const points = times.map((t, i) => `${(100 * (t - start) / Math.max(1, end - start)).toFixed(2)},${
    (40 - 38 * values[i] / last).toFixed(2)}`).join(' ');
  return `<figure class="demand-progress"><svg viewBox="0 0 100 40" preserveAspectRatio="none" role="img"
    aria-label="Distance run by the team through the match, ${fmt(last / 1000, 1, ' km')} in total">
    <polyline points="${points}" fill="none" stroke="currentColor" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>
    <figcaption>Distance through the match</figcaption></figure>`;
}
/** HTML chips for review flags (severity watch/review/info, "_DEMO" stripped); a "No flags" chip when empty. */
function flagLabel(flags) {
  if (!flags?.length) return '<span class="flag none">No flags</span>';
  return flags.map(flag => {
    const severity = ['watch', 'review'].includes(flag.severity) ? flag.severity : 'info';
    const label = (flag.code || 'Flag').replace(/_DEMO/g, '').replace(/_/g, ' ').toLowerCase();
    return `<span class="flag ${severity}">${escapeHtml(label)}</span>`;
  }).join('');
}
/** Render the filtered, sorted performance review (totals and player rows); placeholders when review is null. */
function renderPerformanceReview(review) {
  if (!review) {
    $('performanceSummary').innerHTML = '<div><small>Distance</small><strong>-</strong></div><div><small>High-intensity distance</small><strong>-</strong></div><div><small>Review flags</small><strong>-</strong></div>';
    $('performanceRows').innerHTML = '<div class="performance-empty">Loading match review...</div>';
    $('reviewCount').textContent = '';
    return;
  }
  const players = (review.players || []).map(player => ({...playerById(player.player_id), ...player}));
  const rows = reviewPlayers(players, {team: $('reviewTeam').value, query: $('reviewSearch').value, sort: $('reviewSort').value});
  /** Sum of a numeric field over the visible rows, skipping missing values; null when none are present. */
  const total = field => {
    const values = rows.map(p => p[field]).filter(value => value != null && Number.isFinite(Number(value)));
    return values.length ? values.reduce((sum, value) => sum + Number(value), 0) : null;
  };
  const distance = total('distance_m'), highIntensity = total('high_intensity_distance_m');
  const flags = rows.reduce((sum, player) => sum + (player.flags?.length || 0), 0);
  // Body-load actions (body_load_v1) per player, with the hardest one to replay on the match page.
  const loads = new Map();
  for (const action of state.bodyLoad?.actions || []) {
    const entry = loads.get(action.player_id) || {high: 0, total: 0, worst: null};
    entry.total++;
    if (action.level === 'high') entry.high++;
    if (!entry.worst || (action.level === 'high') > (entry.worst.level === 'high')
      || action.level === entry.worst.level && action.peak_value > entry.worst.peak_value) entry.worst = action;
    loads.set(action.player_id, entry);
  }
  const shownHigh = rows.reduce((sum, p) => sum + (loads.get(Number(p.player_id))?.high || 0), 0);
  /** Highest visible value of a field, at least 1. */
  const most = field => Math.max(1, ...rows.map(p => Number(p[field]) || 0));
  const topDistance = most('distance_m'), topIntensity = most('high_intensity_distance_m');
  /** A number with a bar scaled to the highest visible player. */
  const barred = (value, top, digits, unit) => `<b>${fmt(value, digits, unit)}</b>
    <i class="demand-bar" aria-hidden="true"><u style="width:${Math.min(100, 100 * (Number(value) || 0) / top)}%"></u></i>`;
  /** Body-load cell: counts and a replay of the hardest action on the match page. */
  const loadCell = p => {
    const entry = loads.get(Number(p.player_id));
    if (!entry) return '<span data-label="Body load"><b>0</b><small>no flagged action</small></span>';
    // Opens 1.5 s before the action, on a 10 Hz tracking sample of the same period.
    const replay = arenaHash({match: state.matchId, period: entry.worst.period,
      t: Math.max(0, Math.round((entry.worst.start_ms - 1500) / 100) * 100),
      player: Number(p.player_id), camera: 'chase'});
    return `<span data-label="Body load"><b>${entry.high} high</b><small>${entry.total} flagged</small>
      <a class="demand-replay" href="${escapeHtml(replay)}">Replay the hardest</a></span>`;
  };
  $('reviewCount').textContent = `${rows.length} of ${players.length} players`;
  $('performanceSummary').innerHTML = `<div><small>Distance</small><strong>${fmt(distance == null ? null : distance / 1000, 1, ' km')}</strong></div><div><small>High-intensity distance</small><strong>${fmt(highIntensity, 0, ' m')}</strong></div><div><small>High body-load actions</small><strong>${state.bodyLoad ? shownHigh : '–'}</strong></div><div><small>Review flags</small><strong>${flags}</strong></div>`;
  // Both teams: home on the left, away on the right, each with its badge, totals, progression and players.
  if (!$('reviewTeam').value && state.meta?.teams?.length === 2) {
    $('performancePanel').classList.add('two-teams');
    // Same capture listener as the team toggle: the optional club badges are often absent.
    if (!$('performanceRows').dataset.badgeFallback) {
      $('performanceRows').dataset.badgeFallback = 'on';
      $('performanceRows').addEventListener('error', swapBadge, true);
    }
    $('performanceRows').innerHTML = `<div class="demand-columns">${['home', 'away'].map(side => {
      const team = state.meta.teams.find(t => t.side === side) || {};
      const own = rows.filter(p => Number(p.team_id) === Number(team.team_id));
      /** Team total of a field. */
      const sum = field => own.reduce((total, p) => total + (Number(p[field]) || 0), 0);
      const high = own.reduce((total, p) => total + (loads.get(Number(p.player_id))?.high || 0), 0);
      return `<section class="demand-team" aria-label="${escapeHtml(team.name || side)}">
        <header><img class="badge" src="${teamLogo(team.team_id)}" alt="" width="32" height="32"
          data-fallback="/assets/common/fallback-team.svg"><h3>${escapeHtml(team.name || side)}</h3></header>
        <dl class="demand-totals"><div><dt>Distance</dt><dd>${fmt(sum('distance_m') / 1000, 1, ' km')}</dd></div>
          <div><dt>High intensity</dt><dd>${fmt(sum('high_intensity_distance_m'), 0, ' m')}</dd></div>
          <div><dt>Sprints</dt><dd>${fmt(sum('sprint_count'), 0, '')}</dd></div>
          <div><dt>High body load</dt><dd>${state.bodyLoad ? high : '–'}</dd></div></dl>
        ${progression(side)}
        <ol class="demand-players">${own.map(p => `<li><button type="button" class="demand-player" data-player="${Number(p.player_id)}">
          <span class="demand-name"><b>${escapeHtml(playerName(playerById(p.player_id) || p))}</b><small>${escapeHtml(
            p.position_name || p.position_group || '')}</small></span>
          <span>${barred(p.distance_m, topDistance, 0, ' m')}</span>
          <span>${barred(p.high_intensity_distance_m, topIntensity, 0, ' m')}</span></button>${loadCell(p)}</li>`).join('')}</ol>
      </section>`;
    }).join('')}</div>`;
    $('performanceRows').querySelectorAll('.demand-player').forEach(row =>
      row.addEventListener('click', () => selectPlayer(Number(row.dataset.player))));
    $('performanceNote').textContent = `${review.metric_version} - ${review.limitations?.[0] || 'Experimental monitoring. Not medical injury prediction.'}`;
    return;
  }
  $('performancePanel').classList.remove('two-teams');
  $('performanceRows').innerHTML = rows.map(p => `<button type="button" class="performance-row ${Number(p.player_id) === state.selectedId ? 'active' : ''}" aria-pressed="${Number(p.player_id) === state.selectedId}" data-player="${p.player_id}">
    <span class="review-player"><b>${escapeHtml(playerName(playerById(p.player_id) || p))}</b><small>${escapeHtml(p.team_name)} &middot; ${escapeHtml(p.position_group || p.position_name || '-')}</small></span>
    <span data-label="Distance">${barred(p.distance_m, topDistance, 0, ' m')}</span>
    <span data-label="High intensity">${barred(p.high_intensity_distance_m, topIntensity, 0, ' m')}</span>
    ${loadCell(p)}
    <span data-label="Pose coverage"><b>${fmt(p.pose_coverage_pct, 0, '%')}</b><small>${fmt(p.avg_pose_confidence, 0, '% confidence')}</small></span>
    <span data-label="Review index"><b>${fmt(p.demo_risk_score, 0)}</b><small>Experimental</small></span>
    <span class="review-flags">${flagLabel(p.flags)}</span>
  </button>`).join('') || '<div class="performance-empty">No players match these filters</div>';
  $('performanceRows').querySelectorAll('.performance-row').forEach(row => row.addEventListener('click', () => selectPlayer(Number(row.dataset.player))));
  $('performanceNote').textContent = `${review.metric_version} - ${review.limitations?.[0] || 'Experimental monitoring. Not medical injury prediction.'}`;
}
/** Rebuild the roster and set the timeline slider range (playback clock) and position. */
function updateMatchUI() {
  buildRoster();
  $('timelineSlider').min = Number(state.meta.min_clock_ms ?? state.meta.min_timestamp_ms ?? 0);
  $('timelineSlider').max = Number(state.meta.max_clock_ms ?? state.meta.max_timestamp_ms ?? 1);
  $('timelineSlider').value = playback.time;
}

/** Frame loop: advance playback by elapsed ms; refresh the selected player at most every 200 ms unless scrubbing. */
function loop(now) {
  const dt = now - state.lastTick;
  state.lastTick = now;
  playback.advance(dt);
  if (!scrubbing && (!state._lastRefresh || now - state._lastRefresh > 200)) {
    state._lastRefresh = now;
    void refreshSelected();
  }
  requestAnimationFrame(loop);
}

/** Seek playback to a playback-clock time, sync buffered pose, and refetch player details unless scrubbing. */
async function seekTo(timestamp, {resume = false} = {}) {
  selectionVersion++;
  state.timeline = null;
  await playback.seek(timestamp, {resume});
  syncBufferedPose();
  if (!scrubbing) await refreshSelected(true);
}

/** Re-render the selected player from the pose buffer, reusing the last snapshot if same period and within 500 ms. */
function syncBufferedPose() {
  if (!state.currentFrame?.poseBuffer || !state.selectedId) return;
  const current = state.playerSnapshot;
  const reusable = Number(current?.player?.player_id) === state.selectedId
    && Number(current?.period) === Number(state.currentPeriod)
    && Math.abs(Number(current?.timestamp_ms) - state.currentMs) <= 500;
  renderSelected(
    reusable
      ? current
      : {player: playerById(state.selectedId), timestamp_ms: state.currentMs, period: state.currentPeriod}
  );
}

$('playerSearch').addEventListener('input', buildRoster);
for (const id of ['reviewSearch', 'reviewTeam', 'reviewSort']) {
  $(id).addEventListener(id === 'reviewSearch' ? 'input' : 'change', () => renderPerformanceReview(state.performanceReview));
}
$('seekTime').addEventListener('input', () => $('seekTime').setCustomValidity(''));
$('seekForm').addEventListener('submit', event => {
  event.preventDefault();
  const time = parseSeekTime($('seekTime').value, state.meta?.periods || []);
  if (time == null) {
    $('seekTime').setCustomValidity(`Enter a match time (mm:ss) up to ${fmtTime(state.meta?.max_timestamp_ms)}; prefix "2H " for the second half when the time exists in both halves.`);
    $('seekTime').reportValidity();
    return;
  }
  $('seekTime').setCustomValidity('');
  void seekTo(time, {resume: playback.playing});
});
$('playButton').addEventListener('click', () => playback.toggle());
$('reloadSegment').addEventListener('click', () => playback.seek(playback.time, {resume: playback.playing, reload: true}));
let seekTimer, scrubbing = false, resumeAfterScrub = false;
$('timelineSlider').addEventListener('pointerdown', () => {
  scrubbing = true;
  resumeAfterScrub = playback.playing;
  playback.pause();
});
$('timelineSlider').addEventListener('input', event => {
  if (!state.meta) return;
  playback.pause();
  clearTimeout(seekTimer);
  const target = Number(event.target.value);
  playback.onTime(target);
  if (playback.cached(target)) void seekTo(target);
  else seekTimer = setTimeout(() => { void seekTo(target); }, 60);
});
/** End a timeline scrub: cancel the pending seek and seek to the slider value, resuming if it was playing. */
function finishScrub() {
  clearTimeout(seekTimer);
  const resume = scrubbing && resumeAfterScrub;
  scrubbing = false;
  resumeAfterScrub = false;
  void seekTo(Number($('timelineSlider').value), {resume});
}
$('timelineSlider').addEventListener('change', finishScrub);
window.addEventListener('pointerup', () => { if (scrubbing) finishScrub(); });
window.addEventListener('pointercancel', () => { if (scrubbing) finishScrub(); });
$('playbackSpeed').addEventListener('change', event => { playback.speed = Number(event.target.value); });
document.querySelectorAll('[data-seek-offset]').forEach(button => button.addEventListener('click', () => {
  void seekTo(playback.time + Number(button.dataset.seekOffset));
}));
$('cameraPreset').addEventListener('change', event => pitch.scene3d.resetCamera(event.target.value));
$('resetCamera').addEventListener('click', () => pitch.scene3d.resetCamera($('cameraPreset').value));
$('fullscreenMatch').addEventListener('click', async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await $('matchPanel').requestFullscreen();
  } catch (error) { $('frameInfo').textContent = `Fullscreen unavailable: ${error.message}`; }
});
document.addEventListener('fullscreenchange', () => window.dispatchEvent(new Event('resize')));
document.addEventListener('keydown', event => {
  if (
    event.defaultPrevented ||
      document.querySelector('dialog[open]') ||
      !state.meta ||
      !workspaceVisible() ||
      /INPUT|SELECT|TEXTAREA|BUTTON/.test(event.target.tagName)
  ) return;
  if (event.code === 'Space') { event.preventDefault(); playback.toggle(); }
  if (event.code === 'ArrowLeft' || event.code === 'ArrowRight') {
    event.preventDefault();
    void seekTo(playback.time + (event.code === 'ArrowLeft' ? -1 : 1) * (event.shiftKey ? 1000 : 100));
  }
});
document.addEventListener('visibilitychange', () => { state.lastTick = performance.now(); });
$('eventStream').addEventListener('click', event => {
  const row = event.target.closest('[data-clock]');
  if (row && row.dataset.clock !== '') void seekTo(Number(row.dataset.clock));
});
for (const [selector, field, dataset, action] of [
  ['.view-btn', 'view', 'view', value => pitch.setView(value)],
  ['.layer-btn', 'matchLayer', 'layer', value => pitch.setLayer(value)],
  ['.pose-view', 'poseView', 'poseView', value => {
    drawPose($('poseCanvas'), state.playerSnapshot, value);
    setPoseView($('poseCanvas'), value);
  }],
]) {
  document.querySelectorAll(selector).forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll(selector).forEach(item => item.classList.toggle('active', item === button));
    state[field] = button.dataset[dataset];
    action(state[field]);
  }));
}
window.addEventListener('resize', () => {
  pitch.draw();
  if (state.currentFrame && $('spaceCanvas')) drawSpaceProxy($('spaceCanvas'), state.currentFrame, state.meta);
  if (state.playerSnapshot) renderSelected(state.playerSnapshot);
  if (state.timeline) drawTimeline(
    $('timelineChart'),
    state.timeline.points,
    state.currentMs,
    state.timeline.start_ms,
    state.timeline.end_ms
  );
});

window.lucide.createIcons();
setupAnalysis({api, getContext: () => ({matchId: state.matchId, playerId: state.selectedId, period: state.currentPeriod,
  timestampMs: state.currentMs, frame: state.currentFrame, meta: state.meta})});
setupPanels();
boot();
