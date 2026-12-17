/* Live drawer: match statistics and body load folded up to the playhead (live_match_v1, body_load_v1). */
import {activeLoads, firstAfter, limbText, loadLabel, loadRanking, loadReason} from './body-load.js';
import {playerName} from './identity.js';
import {clockLabel} from './studio.js';
import {clockToMatch, escapeHtml} from './workspace.js';

const REFRESH_MS = 250;
const MINUTE_MS = 60000;
const SPAN_MINUTES = 20;
const ROWS = [
  ['shots', 'Shots', n => String(n)],
  ['threat', 'Threat of passes tried', n => n.toFixed(2)],
  ['passes', 'Passes completed', n => String(n)],
  ['accuracy', 'Pass accuracy', n => n == null ? '–' : `${Math.round(n * 100)}%`],
  ['engagements', 'Defensive duels', n => String(n)],
  ['distance', 'Distance', n => window.posePackage?.demo ? `${Math.round(n)} m` : `${(n / 1000).toFixed(1)} km`],
  ['high', 'High body load', n => String(n)],
];

/** Value of a cumulative series at a clock: the last completed step, or zero before the first. */
export function seriesAt(series, side, clock) {
  let low = 0, high = series?.clock_ms.length || 0;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (series.clock_ms[middle] <= clock) low = middle + 1;
    else high = middle;
  }
  return low ? series[side][low - 1] : 0;
}

/** Everything that has happened up to a clock, per side. Nothing after the playhead is counted. */
export function foldLedger(ledger, clock) {
  /** Zero counters for one team. */
  const empty = () => ({shots: 0, goals: 0, threat: 0, passes: 0, attempts: 0, engagements: 0, high: 0});
  const totals = {home: empty(), away: empty()};
  for (const [at, kind, side, , value] of ledger.ticks) {
    if (at > clock) break;
    const team = totals[side];
    if (kind === 'pass') { team.attempts++; team.passes += value; }
    else if (kind === 'shot') team.shots++;
    else if (kind === 'goal') team.goals++;
    else if (kind === 'engagement') team.engagements++;
    else if (kind === 'threat') team.threat += value;
  }
  for (const side of ['home', 'away']) {
    const team = totals[side];
    team.accuracy = team.attempts ? team.passes / team.attempts : null;
    team.distance = seriesAt(ledger.distance_m, side, clock);
    team.possession = seriesAt(ledger.possession_s, side, clock);
  }
  return totals;
}

/** Threat per playback minute and side for the minutes ending at the playhead. */
export function threatByMinute(ledger, clock, minutes = SPAN_MINUTES) {
  const last = Math.floor(clock / MINUTE_MS), first = Math.max(0, last - minutes + 1);
  const bins = Array.from({length: minutes}, (_, i) => ({minute: first + i, home: 0, away: 0}));
  for (const [at, kind, side, , value] of ledger.ticks) {
    if (at > clock) break;
    const index = Math.floor(at / MINUTE_MS) - first;
    if (kind === 'threat' && index >= 0) bins[index][side] += value;
  }
  return bins;
}

/** Kit colour, lightened when it would disappear on the dark panel. */
export function readableColour(hex, fallback) {
  if (!/^#[\da-f]{6}$/i.test(hex || '')) return fallback;
  const channels = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const light = (.2126 * channels[0] + .7152 * channels[1] + .0722 * channels[2]) / 255;
  if (light >= .32) return hex;
  const mix = (.42 - light) / (1 - light);
  return `#${channels.map(v => Math.round(v + (255 - v) * mix).toString(16).padStart(2, '0')).join('')}`;
}

/** Mirrored bars of threat per minute: home upwards, away downwards. */
function drawMomentum(canvas, bins, colours) {
  const ratio = window.devicePixelRatio || 1, {width, height} = canvas.getBoundingClientRect();
  if (!width) return;
  if (canvas.width !== Math.round(width * ratio)) canvas.width = Math.round(width * ratio);
  if (canvas.height !== Math.round(height * ratio)) canvas.height = Math.round(height * ratio);
  const c = canvas.getContext('2d');
  c.setTransform(ratio, 0, 0, ratio, 0, 0);
  c.clearRect(0, 0, width, height);
  const top = Math.max(.1, ...bins.flatMap(bin => [bin.home, bin.away]));
  const step = width / bins.length, middle = height / 2;
  bins.forEach((bin, i) => {
    for (const [side, direction] of [['home', -1], ['away', 1]]) {
      const size = bin[side] / top * (middle - 2);
      c.fillStyle = colours[side];
      c.fillRect(i * step + 1, direction < 0 ? middle - size : middle + 1, Math.max(1, step - 2), size);
    }
  });
  c.fillStyle = '#f4f6ec55';
  c.fillRect(0, middle, width, 1);
}

/** Markup of the match panel. Values are filled in by `update`. */
const matchPanel = () => `<div class="live-score">
    <span data-team="home"></span><strong data-score></strong><span data-team="away"></span>
  </div>
  <div class="live-possession"><span data-share="home"></span><i><b></b></i><span data-share="away"></span></div>
  <p class="live-caption">Possession so far</p>
  <table class="live-table"><caption class="visually-hidden">Match statistics up to the playhead</caption>
    <thead class="visually-hidden"><tr><th scope="col">Home</th><th scope="col">Statistic</th><th scope="col">Away</th></tr></thead>
    <tbody>${ROWS.map(([key, label]) => `<tr data-row="${key}"><td></td><th scope="row">${label}</th><td></td></tr>`).join('')}</tbody>
  </table>
  <h3>Threat per minute</h3>
  <canvas class="live-momentum" role="img"></canvas>
  <p class="live-caption">Last ${SPAN_MINUTES} minutes. Sum of
    ${window.posePackage?.demo ? 'simulated' : 'SkillCorner'} xthreat of every pass tried.</p>
  <h3>Now</h3>
  <dl class="live-now"><dt>On the ball</dt><dd data-carrier></dd><dt>Fastest player</dt><dd data-fastest></dd></dl>
  <h3>Latest</h3>
  <ol class="live-feed" data-feed></ol>`;

/** Markup of the body-load panel. Values are filled in by `update`. */
const loadPanel = () => `<h3 data-player-title>Selected player</h3>
  <p class="live-caption load-promise" data-player-hint>Replay shows an action from behind the player in slow motion, with the
    loaded limb coloured. It marks a potential risk; it doesn't predict an injury.</p>
  <ol class="load-player" data-player-actions></ol>
  <h3>Now</h3>
  <ul class="load-now" data-now></ul>
  <button type="button" class="btn" data-next-load>Next high-load action</button>
  <h3>Most loaded so far</h3>
  <p class="live-caption">Choose a player to see their actions.</p>
  <ol class="load-ranking" data-ranking></ol>
  <details><summary>How it works</summary><p>A limb turns yellow or red during an action that
    loads it hard: braking, cutting, sprinting or landing on a hand.</p><p data-policy></p></details>`;

/** Bind the two live panels. `onJump(clock, player)` moves the replay to one moment. */
export function createLiveStats({match, load, onJump, onReplay = () => {}, onSelect = () => {}}) {
  match.innerHTML = matchPanel();
  load.innerHTML = loadPanel();
  /** First element of either panel matching a selector. */
  const el = selector => match.querySelector(selector) || load.querySelector(selector);
  let meta = null, ledger = null, actions = null, colours = {}, last = 0, shownAt = 0, written = {}, selected = null;

  /** Update text or markup only when it changed, so the panel does not flicker or lose focus. */
  function write(key, element, value, html = false) {
    if (written[key] === value) return;
    written[key] = value;
    if (html) element.innerHTML = value;
    else element.textContent = value;
  }
  /** Match-clock label of a playback clock. */
  function when(clock) {
    const moment = clockToMatch(clock, meta.periods);
    return moment ? clockLabel(moment.timestamp_ms).split('.')[0] : '';
  }
  /** Roster entry by provider id. */
  const player = id => meta.players.find(p => p.player_id === id);
  /** Side of a player's team. */
  const sideOf = id => meta.teams.find(t => t.team_id === player(id)?.team_id)?.side;
  /** A button that moves the replay to one action or event. */
  const jumpButton = (clock, id, text, detail, level = '') =>
    `<button type="button" data-jump="${Number(clock)}" data-player="${id == null ? '' : Number(id)}"
      ${level ? `data-level="${level}"` : ''}><time>${when(clock)}</time><span>${escapeHtml(text)}
      ${detail ? `<small>${escapeHtml(detail)}</small>` : ''}</span></button>`;

  /** Shots and goals plus the latest high loads, newest first. */
  function feed(clock) {
    const items = [];
    for (let i = ledger.ticks.length - 1; i >= 0 && items.length < 4; i--) {
      const [at, kind, side, id] = ledger.ticks[i];
      if (at > clock || kind !== 'shot' && kind !== 'goal') continue;
      if (items.some(item => item.clock === at && item.player === id)) continue;
      const scored = ledger.ticks.some(t => t[0] === at && t[1] === 'goal' && t[3] === id);
      items.push({clock: at, player: id, text: scored ? 'Goal' : 'Shot', detail:
        `${playerName(player(id)) || 'Unknown player'}, ${meta.teams.find(t => t.side === side)?.short_name || side}`});
    }
    return items.map(i => `<li>${jumpButton(i.clock - 4000, i.player, i.text, i.detail)}</li>`).join('')
      || '<li class="live-empty">No shots yet.</li>';
  }

  /** Redraw the match panel for this moment. */
  function showMatch(clock, frame) {
    const totals = foldLedger(ledger, clock);
    for (const side of ['home', 'away']) {
      totals[side].high = actions ? actions.slice(0, firstAfter(actions, clock))
        .filter(a => a.level === 'high' && sideOf(a.player_id) === side).length : 0;
    }
    write('score', el('[data-score]'), `${totals.home.goals} – ${totals.away.goals}`);
    const all = totals.home.possession + totals.away.possession;
    const share = all ? totals.home.possession / all : .5;
    write('home', el('[data-share="home"]'), all ? `${Math.round(share * 100)}%` : '–');
    write('away', el('[data-share="away"]'), all ? `${100 - Math.round(share * 100)}%` : '–');
    el('.live-possession b').style.width = `${share * 100}%`;
    for (const [key, , format] of ROWS) {
      const cells = match.querySelectorAll(`[data-row="${key}"] td`);
      write(`${key}h`, cells[0], format(totals.home[key]));
      write(`${key}a`, cells[1], format(totals.away[key]));
    }
    const bins = threatByMinute(ledger, clock);
    drawMomentum(el('.live-momentum'), bins, colours);
    write('carrier', el('[data-carrier]'), playerName(player(frame.ball?.possession_player_id)) || 'Nobody');
    const fastest = frame.players.filter(p => Number.isFinite(p.speed_mps))
      .sort((a, b) => b.speed_mps - a.speed_mps)[0];
    write('fastest', el('[data-fastest]'), fastest
      ? `${playerName(player(fastest.player_id))}, ${(fastest.speed_mps * 3.6).toFixed(0)} km/h` : 'Unavailable');
    write('feed', el('[data-feed]'), feed(clock), true);
  }

  /** Redraw the body-load panel for this moment. */
  function showLoad(clock) {
    const now = [...activeLoads(actions, clock).values()].map(({action}) => action);
    write('now', el('[data-now]'), now.map(a => `<li data-level="${a.level}">
      <strong>${escapeHtml(playerName(player(a.player_id)) || String(a.player_id))}</strong>
      ${escapeHtml(loadLabel(a))}<small>${escapeHtml(loadReason(a))}${a.side || a.kind === 'sprint' ? ''
        : escapeHtml(`, ${limbText(a)}`)}</small></li>`).join('') || '<li class="live-empty">No flagged action.</li>', true);
    const ranking = loadRanking(actions, clock).slice(0, 6);
    const top = Math.max(1, ...ranking.map(row => row.total));
    write('ranking', el('[data-ranking]'), ranking.map(row => `<li>
      <button type="button" data-select="${Number(row.player_id)}"
        ${row.player_id === selected ? 'aria-current="true"' : ''}>${escapeHtml(playerName(player(row.player_id))
        || String(row.player_id))}</button>
      <i aria-hidden="true"><b style="width:${100 * row.high / top}%"></b><u style="width:${100 * (row.total - row.high) / top}%"></u></i>
      <small>${row.high} high, ${row.total} in total</small></li>`).join('')
      || '<li class="live-empty">No flagged action yet.</li>', true);
    showPlayer(clock);
  }

  /** Every flagged action of the selected player, in the whole match, each with a replay. */
  function showPlayer(clock) {
    const name = selected == null ? '' : playerName(player(selected)) || String(selected);
    write('playerTitle', el('[data-player-title]'), name ? `${name}: flagged actions` : 'Selected player');
    const own = selected == null ? [] : actions.map((action, index) => ({action, index}))
      .filter(({action}) => action.player_id === selected);
    write('playerActions', el('[data-player-actions]'), selected == null
      ? '<li class="live-empty">Select a player on the pitch or in the list below.</li>'
      : own.map(({action, index}) => `<li data-level="${action.level}"${action.start_clock_ms <= clock
        && clock <= action.end_clock_ms + 900 ? ' data-active' : ''}><time>${when(action.start_clock_ms)}</time>
        <span>${escapeHtml(loadLabel(action))}<small>${escapeHtml(loadReason(action))}</small></span>
        <button type="button" class="btn" data-replay="${index}">Replay</button></li>`).join('')
        || '<li class="live-empty">No flagged action for this player.</li>', true);
  }

  load.addEventListener('click', event => {
    const replay = event.target.closest('[data-replay]');
    if (replay && actions) onReplay(actions[Number(replay.dataset.replay)]);
    const choice = event.target.closest('[data-select]');
    if (choice) onSelect(Number(choice.dataset.select));
  });
  for (const host of [match, load]) host.addEventListener('click', event => {
    const target = event.target.closest('[data-jump]');
    if (target) onJump(Number(target.dataset.jump), target.dataset.player ? Number(target.dataset.player) : null);
  });
  el('[data-next-load]').addEventListener('click', () => {
    const next = actions?.slice(firstAfter(actions, last + 1600)).find(a => a.level === 'high');
    if (next) onJump(next.start_clock_ms - 1500, next.player_id);
  });

  return {
    /** Show one match. A missing document leaves its panel with an explanation instead of zeros. */
    setMatch(nextMeta, nextLedger, body) {
      meta = nextMeta;
      ledger = nextLedger;
      actions = body?.actions || null;
      written = {};
      /** Provider team by side. */
      const team = side => meta.teams.find(t => t.side === side) || {};
      colours = {home: readableColour(team('home').jersey_color, '#69b9ef'),
        away: readableColour(team('away').jersey_color, '#f4f6ec')};
      if (colours.home === colours.away) colours.away = '#9db843';
      for (const side of ['home', 'away']) {
        match.style.setProperty(`--${side}`, colours[side]);
        el(`[data-team="${side}"]`).textContent = team(side).short_name || side;
      }
      match.dataset.state = ledger ? 'ready' : 'unavailable';
      load.dataset.state = actions ? 'ready' : 'unavailable';
      el('.live-momentum').setAttribute('aria-label',
        `Threat per minute. ${team('home').short_name} above the line, ${team('away').short_name} below.`);
      const policy = body?.policy;
      el('[data-policy]').textContent = policy ? `${body.metric_version}. Braking or cutting from at least `
        + `${policy.moving_mps} m/s is flagged at ${policy.braking_mps2} m/s² and high at ${policy.hard_braking_mps2} m/s² `
        + `or over a knee bent less than ${policy.shallow_knee_deg}°. Sprints start at ${(policy.sprint_mps * 3.6).toFixed(0)} `
        + `km/h. ${body.limitations.join(' ')}` : '';
    },
    /** Follow the playhead. Work is limited to four refreshes a second while playing. */
    update(clock, frame, panel, {force = false, player = null} = {}) {
      const now = performance.now();
      if (player !== selected) { selected = player; force = true; }
      if (!meta || !force && now - shownAt < REFRESH_MS) return;
      last = clock;
      shownAt = now;
      if (panel === 'match' && ledger) showMatch(clock, frame);
      if (panel === 'load' && actions) showLoad(clock);
    },
    /** Team colours used by the panel, shared with the pitch surface. */
    get colours() { return colours; },
    /** Forget the match before another one loads. */
    clear() { meta = ledger = actions = null; written = {}; last = shownAt = 0; },
  };
}
