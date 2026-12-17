/* Native Research Lab pages over processed, period-aware tracking and Dynamic Events. */
import {api} from './api.js';
import {drawPreview} from './insights.js';
import {arenaHash, labHash} from './router.js';
import {clockLabel} from './studio.js';
import {escapeHtml} from './workspace.js';

const WINDOW_MS = 10_000;
const PAGE_SIZE = 24;
/** Match data control by id. */
const $ = id => document.getElementById(id);
/** Human-readable display of a source event label. */
const label = value => value ? String(value).replace(/_/g, ' ') : '—';
/** Match time and period beside a sample or event, in the same format as Studio. */
const when = (timestamp, period) => `${clockLabel(timestamp)} · P${period}`;
/** One escaped label/value pair for a selector. */
const option = (value, text) => `<option value="${escapeHtml(value)}">${escapeHtml(text)}</option>`;
/** Metres to two decimals; missing values remain explicit. */
const metres = value => Number.isFinite(value) ? `${value.toFixed(2)} m` : '—';
/** Parse the match time entered as minutes and seconds, with optional fractional seconds. */
function parseMatchTime(value) {
  const parts = /^(\d{1,4}):([0-5]?\d)(?:[.,](\d{1,3}))?$/.exec(value.trim());
  if (!parts) return null;
  return (Number(parts[1]) * 60 + Number(parts[2])) * 1000 + Number((parts[3] || '').padEnd(3, '0'));
}

/** Match an arbitrary playhead to an available sample with a one-frame maximum offset. */
export function nearestTrackingFrame(frames, clock) {
  let best = -1, offset = 101;
  for (const [i, frame] of frames.entries()) {
    const delta = Math.abs(frame.clock_ms - clock);
    if (delta < offset) { best = i; offset = delta; }
  }
  return best;
}

/** Shared match context and the two Lab data pages. */
export function createMatchData() {
  let token = 0, request = 0, state = null;
  const form = $('dataTimeForm'), slider = $('dataFrame');

  /** Selected period by playback clock, with consistent bounds from match metadata. */
  function periodAt(clock) {
    return state.meta.periods.find(period => clock >= period.clock_start_ms && clock <= period.clock_end_ms);
  }

  /** Update the Lab URL for the current frame while preserving the episode of origin. */
  function link(section, clock, player, match = state.meta.match_id) {
    if (section === 'replay' && $('matchReport')?.open) {
      const period = state.meta.periods.find(p => clock >= p.clock_start_ms && clock <= p.clock_end_ms);
      if (period) return arenaHash({match, player, period: period.period, t: clock - period.clock_offset_ms});
    }
    return labHash(section, {...state.route.params, match, clock, player});
  }

  /** Carry the currently inspected match data into the other Lab pages. */
  function syncLabNav(clock, player) {
    for (const tab of document.querySelectorAll('#researchTabs a[data-tab^="lab/"]')) {
      tab.href = link(tab.dataset.tab.split(' ')[0].slice(4), clock, player);
    }
    for (const other of document.querySelectorAll('.source-switch a')) other.href = link(other.dataset.source, clock, player);
  }

  /** Empty, busy and failed page states with one in-place recovery action. */
  function pageStatus(message, retry) {
    const node = $('matchDataStatus');
    node.hidden = !message;
    node.textContent = message;
    if (!retry) return;
    const button = document.createElement('button');
    button.className = 'btn btn-ghost';
    button.textContent = 'Retry';
    button.addEventListener('click', retry);
    node.append(button);
  }

  /** Render the shared toolbar and show controls for the current page. */
  function setupControls(matches) {
    const {meta, route, clock} = state;
    const events = route.section === 'events';
    $('dataMatch').innerHTML = matches.map(match =>
      option(match.match_id, `${match.home_team_name} v ${match.away_team_name}`)).join('');
    $('dataMatch').value = String(meta.match_id);
    $('dataPlayer').innerHTML = option('', events ? 'All players' : 'All positions') + meta.players.map(player =>
      option(player.player_id, `${player.short_name} · ${state.teams.get(player.team_id)?.name || ''}`)).join('');
    $('dataPlayer').value = meta.players.some(player => player.player_id === route.params.player)
      ? String(route.params.player) : '';
    $('dataTypeLabel').hidden = !events;
    $('dataNearLabel').hidden = !events;
    $('dataNear').checked = events && route.params.clock != null && Boolean(periodAt(clock));
    $('dataEventType').innerHTML = option('', 'All events');
    $('dataPeriod').innerHTML = (events ? option('', 'All periods') : '') + meta.periods.map(period =>
      option(period.period, `Period ${period.period}`)).join('');
    const initial = periodAt(clock);
    $('dataPeriod').value = events && !$('dataNear').checked ? '' : String(initial?.period ?? meta.periods[0]?.period);
    $('dataPeriod').disabled = false;
    $('dataTime').value = initial ? clockLabel(clock - initial.clock_offset_ms) : '';
    form.hidden = !meta.periods.length;
    $('dataTime').setCustomValidity('');
    $('trackingPage').hidden = events;
    $('eventsPage').hidden = !events;
  }

  /** Load match metadata and open the requested page without starting the full-match player. */
  async function open(route) {
    const current = ++token;
    request += 1;
    state = null;
    $('matchDataContent').hidden = true;
    pageStatus('Loading match data…');
    try {
      const matches = await api.matches();
      if (token !== current) return;
      if (!matches.length) return pageStatus('Process a competition match to inspect its data.');
      const match = matches.find(row => row.match_id === route.params.match) || matches[0];
      const meta = await api.meta(match.match_id);
      if (token !== current) return;
      const clock = route.params.match === match.match_id && route.params.clock != null
        ? route.params.clock : meta.min_clock_ms;
      state = {route, meta, clock, frames: [], index: -1, events: [], offset: 0,
        players: new Map(meta.players.map(player => [player.player_id, player])),
        teams: new Map(meta.teams.map(team => [team.team_id, team]))};
      setupControls(matches);
      pageStatus('');
      $('matchDataContent').hidden = false;
      if (route.section === 'events') await loadEvents(); else await loadTracking(clock);
    } catch (error) {
      if (token === current) pageStatus(`Match data could not load. ${error.message}`, () => open(route));
    }
  }

  /** Read a short tracking-only window around the selected playback time. */
  async function loadTracking(clock) {
    const current = ++request;
    state.clock = clock;
    state.frames = [];
    state.index = -1;
    const period = periodAt(clock);
    showFrame(-1, period ? 'Loading tracking samples…' : 'This playback time is outside the tracked periods.');
    if (!period) return;
    $('dataPeriod').value = String(period.period);
    $('dataTime').value = clockLabel(clock - period.clock_offset_ms);
    try {
      const start = Math.max(0, period.clock_start_ms, clock - WINDOW_MS / 2);
      const result = await api.trackingWindow(state.meta.match_id, start, WINDOW_MS);
      if (current !== request) return;
      state.frames = result.frames.filter(frame => frame.period === period.period);
      showFrame(nearestTrackingFrame(state.frames, clock), 'No tracking sample within 100 ms of this time.');
    } catch (error) {
      if (current !== request) return;
      showFrame(-1, `Tracking samples could not load. ${error.message}`);
      const retry = document.createElement('button');
      retry.className = 'btn btn-ghost';
      retry.textContent = 'Retry';
      retry.addEventListener('click', () => loadTracking(clock));
      $('trackingDetails').append(retry);
    }
  }

  /** Render the pitch using existing tracking coordinates, source detection flags and kit colours. */
  function drawFrame() {
    const frame = state.frames[state.index], canvas = $('trackingSamplePitch');
    const player = Number($('dataPlayer').value);
    drawPreview(canvas, {
      pitch: {length_m: state.meta.pitch_length, width_m: state.meta.pitch_width},
      players: (frame?.players || []).filter(row => Number.isFinite(row.x) && Number.isFinite(row.y)).map(row => {
        const participant = state.players.get(row.player_id);
        const team = state.teams.get(participant?.team_id);
        return [row.x, row.y, team?.jersey_color || team?.color, row.is_detected, row.player_id, participant?.number];
      }),
      carrier_id: player,
      ball: Number.isFinite(frame?.ball?.x) && Number.isFinite(frame?.ball?.y) ? frame.ball : null,
    }, {fullPitch: true});
  }

  /** Update the sample positions and the table sourced from that same frame. */
  function showFrame(index, message = '') {
    state.index = index;
    const frame = state.frames[index], player = Number($('dataPlayer').value);
    if (frame) {
      state.clock = frame.clock_ms;
      $('dataTime').value = clockLabel(frame.timestamp_ms);
      syncLabNav(frame.clock_ms, player || null);
    }
    slider.max = String(Math.max(0, state.frames.length - 1));
    slider.value = String(Math.max(0, index));
    slider.disabled = !state.frames.length;
    $('dataFrameBack').disabled = index <= 0;
    $('dataFrameNext').disabled = index >= state.frames.length - 1;
    $('dataFrameTime').textContent = frame ? when(frame.timestamp_ms, frame.period) : '—';
    $('trackingSampleStatus').textContent = frame
      ? `Frame ${frame.frame} · Dashed markers indicate source extrapolation` : message;
    slider.setAttribute('aria-valuetext', frame ? when(frame.timestamp_ms, frame.period) : 'No sample selected');
    drawFrame();
    const detail = $('trackingDetails');
    detail.innerHTML = '<h2>Positions</h2>';
    if (!frame) {
      detail.innerHTML += '<p>Position values appear when a tracking sample is selected.</p>';
      return;
    }
    const positions = player ? frame.players.filter(row => row.player_id === player) : frame.players;
    const rows = positions.map(row => [state.players.get(row.player_id)?.short_name || row.player_id, row]);
    if (frame.ball) rows.push(['Ball', frame.ball]);
    detail.innerHTML += `${player && !positions.length ? '<p>No tracking row for this player at this sample.</p>' : ''}
      <div class="data-table-wrap"><table class="data-table"><thead><tr><th scope="col">Object</th><th scope="col">X</th>
      <th scope="col">Y</th><th scope="col">Detection</th></tr></thead><tbody>${rows.map(([name, row]) =>
        `<tr><th scope="row">${escapeHtml(name)}</th><td>${metres(row.x)}</td><td>${metres(row.y)}</td><td>${
          row.is_detected == null ? 'Unavailable' : row.is_detected ? 'Detected' : 'Extrapolated'}</td></tr>`).join('')}
      </tbody></table></div><div class="data-links">
      <a class="btn btn-ghost" href="${escapeHtml(link('events', frame.clock_ms, player || null))}">Events near this frame</a>
      <a class="btn btn-ghost" href="${escapeHtml(link('replay', frame.clock_ms, player || null))}">Open in Replay</a></div>`;
  }

  /** Fetch a page of confirmed event rows and keep stale filters from replacing the active view. */
  async function loadEvents({focus = false} = {}) {
    const current = ++request, near = $('dataNear').checked ? periodAt(state.clock) : null;
    const query = {offset: state.offset, limit: PAGE_SIZE};
    if (near) {
      query.clock_ms = state.clock;
      $('dataPeriod').value = String(near.period);
    } else if ($('dataPeriod').value) query.period = $('dataPeriod').value;
    $('dataPeriod').disabled = Boolean(near);
    if ($('dataPlayer').value) query.player_id = $('dataPlayer').value;
    if ($('dataEventType').value) query.event_type = $('dataEventType').value;
    $('eventRows').replaceChildren();
    $('eventDetails').replaceChildren();
    $('eventCount').textContent = 'Loading events…';
    $('eventPager').hidden = true;
    try {
      const result = await api.matchEvents(state.meta.match_id, query);
      if (current !== request) return;
      state.events = result.events;
      $('dataEventType').innerHTML = option('', 'All events') + result.event_types.map(type =>
        option(type, label(type))).join('');
      $('dataEventType').value = query.event_type || '';
      const end = state.offset + state.events.length;
      $('eventCount').textContent = result.total
        ? `${state.offset + 1}–${end} of ${result.total} events` : 'No events match these filters.';
      $('eventRows').innerHTML = state.events.map((row, index) => `<li><button type="button" data-event-index="${index}">
        <time>${when(row.timestamp_ms, row.period)}</time><span><strong>${escapeHtml(label(row.event_subtype || row.event_type))}
        </strong><small>${escapeHtml(state.players.get(row.player_id)?.short_name || row.player_id || '—')}</small></span>
        <span aria-hidden="true">→</span></button></li>`).join('');
      $('eventPager').hidden = result.total <= PAGE_SIZE;
      $('eventPrev').disabled = !state.offset;
      $('eventNext').disabled = end >= result.total;
      if (state.events.length) {
        showEvent(0);
        if (focus) $('eventRows').querySelector('button').focus();
      } else {
        $('eventDetails').innerHTML = '<h2>Event details</h2><p>Try a different player, event type or time window.</p>';
      }
    } catch (error) {
      if (current !== request) return;
      $('eventCount').textContent = `Events could not load. ${error.message}`;
      $('eventRows').innerHTML = '<li><button type="button" class="btn btn-ghost" id="eventRetry">Retry</button></li>';
      $('eventRetry').addEventListener('click', () => loadEvents());
    }
  }

  /** Show one event's normalized location and source fields, with frame-specific navigation. */
  function showEvent(index) {
    const event = state.events[index];
    const name = state.players.get(event.player_id)?.short_name || event.player_id || '—';
    const fields = Object.entries(event.raw || {}).filter(([, value]) => value !== null && value !== '');
    const hasTime = Number.isSafeInteger(event.clock_ms) && Boolean(periodAt(event.clock_ms));
    const actions = hasTime ? `<div class="data-links">
      <a class="btn btn-primary" href="${escapeHtml(link('tracking', event.clock_ms, event.player_id))}">Inspect tracking sample</a>
      <a class="btn btn-ghost" href="${escapeHtml(link('replay', event.clock_ms, event.player_id))}">Open in Replay</a>
      </div>` : '<p>Tracking time unavailable for this event.</p>';
    if (hasTime) syncLabNav(event.clock_ms, event.player_id);
    for (const button of $('eventRows').querySelectorAll('[data-event-index]')) {
      if (Number(button.dataset.eventIndex) === index) button.setAttribute('aria-current', 'true');
      else button.removeAttribute('aria-current');
    }
    $('eventDetails').innerHTML = `<div class="data-panel-heading"><h2>${escapeHtml(label(event.event_subtype || event.event_type))}</h2>
      <span class="chip chip-observed">Source</span></div><p class="event-time">${when(event.timestamp_ms, event.period)}</p>
      <dl class="event-facts">
        <div><dt>Event ID</dt><dd>${escapeHtml(event.event_id)}</dd></div><div><dt>Player</dt><dd>${escapeHtml(name)}</dd></div>
        <div><dt>Event type</dt><dd>${escapeHtml(label(event.event_type))}</dd></div>
        <div><dt>Tracking frame</dt><dd>${event.frame ?? '—'}</dd></div>
        <div><dt>Start on pitch</dt><dd>${metres(event.x_start_pitch)} X · ${metres(event.y_start_pitch)} Y</dd></div>
      </dl>${actions}
      <details class="disclosure"><summary>Source fields (${fields.length})</summary><dl class="event-facts">
      ${fields.map(([key, value]) => `<div><dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd></div>`).join('')}
      </dl></details>`;
  }

  /** Reapply the event filters from the start of the result list. */
  function filterEvents() {
    state.offset = 0;
    void loadEvents();
  }

  $('dataMatch').addEventListener('change', () => {
    location.hash = link(state.route.section, null, null, $('dataMatch').value);
  });
  $('dataPlayer').addEventListener('change', () => {
    if (state.route.section === 'events') filterEvents(); else showFrame(state.index, $('trackingSampleStatus').textContent);
  });
  $('dataPeriod').addEventListener('change', () => {
    if (state.route.section === 'events') filterEvents();
    else void loadTracking(state.meta.periods.find(period => period.period === Number($('dataPeriod').value)).clock_start_ms);
  });
  for (const id of ['dataEventType', 'dataNear']) $(id).addEventListener('change', () => filterEvents());
  $('dataTime').addEventListener('input', () => $('dataTime').setCustomValidity(''));
  form.addEventListener('submit', event => {
    event.preventDefault();
    const input = $('dataTime'), timestamp = parseMatchTime(input.value);
    const period = state.meta.periods.find(row => row.period === Number($('dataPeriod').value)) || periodAt(state.clock);
    if (!period || timestamp == null || timestamp < period.start_timestamp_ms || timestamp > period.end_timestamp_ms) {
      input.setCustomValidity('Enter a tracked match time in the selected period, such as 12:34.5.');
      input.reportValidity();
      return;
    }
    const clock = timestamp + period.clock_offset_ms;
    if (state.route.section === 'tracking') void loadTracking(clock);
    else { state.clock = clock; $('dataNear').checked = true; filterEvents(); }
  });
  slider.addEventListener('input', () => showFrame(Number(slider.value)));
  $('dataFrameBack').addEventListener('click', () => showFrame(state.index - 1));
  $('dataFrameNext').addEventListener('click', () => showFrame(state.index + 1));
  $('eventRows').addEventListener('click', event => {
    const row = event.target.closest('[data-event-index]');
    if (!row) return;
    showEvent(Number(row.dataset.eventIndex));
    if (matchMedia('(max-width: 820px)').matches) {
      $('eventDetails').focus({preventScroll: true});
      $('eventDetails').scrollIntoView({block: 'start'});
    }
  });
  for (const [id, delta] of [['eventPrev', -1], ['eventNext', 1]]) {
    $(id).addEventListener('click', () => { state.offset += delta * PAGE_SIZE; void loadEvents({focus: true}); });
  }
  new ResizeObserver(() => {
    if (state?.route.section === 'tracking' && !$('labMatchData').hidden && !$('matchDataContent').hidden) drawFrame();
  }).observe($('trackingSamplePitch'));

  return {
    open,
    /** Invalidate requests from a hidden page. */
    close() { token += 1; request += 1; state = null; },
  };
}
