/* The match page (docs/architecture.md): a cover that flies into the full-match 3D replay, with pitch layers,
   body-load signals and live data on the same playhead. */
import {api} from './api.js';
import {createDemands} from './demands.js';
import {createArenaAnalysis} from './arena-analysis.js';
import {adjacentEpisode, displayFrame, initialPlayer, located, openingMoment} from './arena-frame.js';
import {ArenaMap} from './arena-map.js';
import {activeLoads, loadLabel} from './body-load.js';
import {ControlFeed} from './control-feed.js';
import {createDescent} from './descent.js';
import {playerName, teamLogo} from './identity.js';
import {createLiveStats} from './live-stats.js';
import {Match3D} from './match3d.js';
import {evidenceLevel, modelCardsHtml} from './model-cards.js';
import {ModelMarks} from './model-marks.js';
import {createDuelPanel, duelTitle, focalAt} from './duel-panel.js';
import {alignedControl, flatSquares, PitchLayers, surfaceCells, SURFACES, threatGradient} from './pitch-layers.js';
import {clockOf, frameAt, PlaybackController} from './playback.js';
import {arenaHash, labHash, studioHash, twinHash} from './router.js';
import {clockLabel, episodeHeadline} from './studio.js';
import {clockToMatch, escapeHtml, matchToClock, periodLabel} from './workspace.js';

/** Element with the given id. */
const $ = id => document.getElementById(id);
/** Write text only when it changed, so a 60 Hz redraw does not disturb layout or assistive technology. */
const setText = (element, text) => { if (element.textContent !== text) element.textContent = text; };
const CAMERA_COPY = {
  chase: 'Chase camera, facing the ball',
  player: 'Player height, facing the ball. Not a measured gaze.',
  broadcast: 'Drag to turn the pitch. Ctrl and scroll to zoom.',
  map: '2D tracking',
};
const LEGENDS = {
  threat: {low: 'Lower', high: 'Higher', flat: 'Brighter squares combine passing threat with control of the space now.',
    relief: 'Higher, brighter squares show passing threat within reach. Dark gaps lack coverage or a reachable player.'},
  space: {flat: 'Each square takes the colour of the team that would get there first.',
    relief: 'Colour is the team that gets there first. Height shows how clearly.'},
};
const URL_INTERVAL_MS = 2000;
/** Shortest gap between draws: each frame at 60 Hz, every second one at 120 or 144 Hz (half the GPU work). */
const FRAME_MS = 13;
const REQUEST_LIMIT_MS = 20000;

/** Load a tracking window with a deadline, so a stalled connection becomes an explained retry. */
function loadSegment(matchId, start, duration, {signal}) {
  const limit = AbortSignal.timeout(REQUEST_LIMIT_MS);
  return api.segment(matchId, start, duration, {signal: AbortSignal.any([signal, limit])}).catch(error => {
    throw limit.aborted ? new Error('The server did not answer in time.') : error;
  });
}

/** Reject match metadata that never arrives instead of leaving the pitch loading. */
function withDeadline(promise) {
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('The server did not answer in time.')), REQUEST_LIMIT_MS);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

/**
 * Create the match page once. Scene, frames and model requests live only while it is open.
 * `onPlace(view)` reports whether the reader is at the cover (`insights`) or on the pitch (`arena`).
 */
export function createArena({isReducedMotion, onPlace}) {
  const view = $('arenaView'), stage = $('arenaStage'), pitch = $('arenaPitch'), seek = $('arenaSeek');
  const compact = window.matchMedia('(max-width: 1000px)');
  let reviewing = false, morphFrame = 0;
  let revision = 0, visible = false, last = null, failure = null;
  let matches = null, meta = null, episodes = [], matchId = null;
  let scene = null, frame = null, time = 0, selected = null, camera = 'broadcast', introduce = false;
  let labels = false, stats = !compact.matches, layers = !compact.matches, presenting = false;
  let surface = 'grass', relief = false, showLoads = true, panel = 'match', cameraBefore = null;
  let marks = null, passes = null, register = null, showPasses = true, showReach = true, replay = null;
  let groups = null, duelOpen = null, duelRequest = 0;
  let goals = [];
  let layerScene = null, threat = null, loadActions = null, onScreen = true, suspended = false, arriving = false;
  let ticking = 0, lastTick = 0, lastSync = 0, scrub = 0, resume = false, flash = '', flashTimer = 0;

  const sourceLinks = document.querySelectorAll('a[data-route="source"]');
  const map = new ArenaMap($('arenaMap'), select);
  const analysis = createArenaAnalysis($('arenaAnalysis'), {onPause: () => controller.pause()});
  const demands = createDemands((id, example) => {
    choose(id);
    inspectPlayer();
    const clock = example && matchToClock(example.period, example.timestamp_ms, meta.periods);
    if (clock != null) {
      endReplay();
      if (duelOpen) duelOpen.started = false;
      jump(clock, false);
    } else sync();
  });
  const feed = new ControlFeed({load: api.pitchControl, onReady: () => draw()});
  const live = createLiveStats({match: $('panelMatch'), load: $('panelLoad'), onJump: (clock, player) => {
    if (player != null) choose(player);
    jump(Math.max(meta?.min_clock_ms ?? 0, clock), true);
  }, onReplay: replayAction, onSelect: player => { choose(player); draw(); }});
  const duels = createDuelPanel({host: $('panelDuel'), onOpen: id => void openDuel(id),
    onJump: clock => jump(Math.max(meta?.min_clock_ms ?? 0, clock), true),
    tacticalHref: b => studioHash(b.match_id, b.episode_id, 'observe')});
  // The standalone library has already shown its cover. Fly the camera without scrolling a second one.
  let approach = 1;
  const descent = createDescent({host: $('descent'), stage, isReducedMotion, onMove});
  const controller = new PlaybackController({
    load: loadSegment,
    windowMs: 8000,
    cacheSize: 8,
    onTime: showTime,
    onFrame: (next, at) => {
      frame = next;
      time = at;
      if (selected == null) choose(initialPlayer(meta, frame, null));
      draw();
    },
    onStatus: showStatus,
    onError: error => {
      const at = controller.time;
      fail(error.message, () => void controller.seek(at, {reload: true}));
    },
  });

  // ---------- messages ----------
  /** Show the most relevant state: loading, missing tracking, missing WebGL, then a short confirmation. */
  function notify() {
    const notice = $('arenaNotice');
    const message = !visible || failure ? ''
      : !meta || controller.loading ? 'Loading tracking and pose…'
      : frame && !frame.players.some(located) ? 'No tracking recorded at this moment.'
        + ($('arenaNext').disabled ? '' : ' Next duel skips ahead.')
      : scene && !scene.renderer ? '3D is unavailable in this browser. Showing the tracking map.'
      : flash;
    setText(notice, message);
    notice.hidden = !message;
  }
  /** Confirm an action for a few seconds. */
  function announce(text) {
    clearTimeout(flashTimer);
    flash = text;
    flashTimer = setTimeout(() => { flash = ''; notify(); }, 4000);
    notify();
  }
  /** Explain a failed request and keep one retry action for exactly that request. */
  function fail(message, retry) {
    approach = 1;
    window.posePackage?.entry?.finish();
    failure = retry;
    $('arenaError').firstElementChild.textContent = message;
    $('arenaError').hidden = false;
    notify();
  }
  /** Remove an error once its replacement has been requested. */
  function clearFailure() {
    failure = null;
    $('arenaError').hidden = true;
  }

  // ---------- drawing ----------
  /** Describe the ball from its source fields without inventing a height or a detection. */
  function ballText(ball) {
    if (!located(ball)) return 'Ball not tracked';
    const height = Number.isFinite(ball.z) ? `, ${ball.z.toFixed(1)} m high` : ', height unknown';
    return (ball.is_detected === false ? 'Ball extrapolated' : 'Ball detected') + height;
  }

  /** Report what is on screen: bodies with pose, tracking-only players, and whether coordinates are blended. */
  function showReadout(shown, drawn) {
    const free = drawn && scene.cameraMode === 'free';
    setText($('arenaCameraInfo'), !drawn ? CAMERA_COPY.map
      : scene.cameraStatus || CAMERA_COPY[free ? 'broadcast' : camera]);
    setText($('arenaBall'), ballText(frame.ball));
    const point = frame.players.find(p => p.player_id === selected);
    const carrier = meta.players.find(p => p.player_id === frame.ball?.possession_player_id);
    setText($('pulseSpeed'), Number.isFinite(point?.speed_mps) ? (point.speed_mps * 3.6).toFixed(1) + ' km/h' : '—');
    const group = frame.ball?.possession_group;
    const owner = meta.teams.find(team => group === team.side || group === team.side + ' team');
    setText($('pulseCarrier'), playerName(carrier) || owner?.short_name || owner?.name || group || '—');
    setText($('pulseDetection'), !located(point) || point.is_detected == null ? '—'
      : point.is_detected ? 'Detected' : 'Extrapolated');
    const tracked = frame.players.filter(located).length;
    const uncertain = drawn ? scene.lowConfidenceCount + scene.unknownConfidenceCount : 0;
    setText($('arenaCoverage'), !drawn ? `${tracked} players tracked`
      : `${scene.poseCount} of ${tracked} players with 3D pose`
        + (uncertain ? `, ${uncertain} with low or unknown confidence` : ''));
    const tracking = window.posePackage?.demo ? 'Simulated tracking sample' : 'Source tracking sample';
    setText($('arenaAlignment'), shown.interpolated ? 'Display blended between 10 Hz samples' : tracking);
  }

  /** Draw one display frame. Analysis and links always receive the unblended source sample. */
  function draw(glide = 0) {
    if (!visible || !scene || !onScreen) return;
    if (!frame) {
      if (!window.posePackage?.entry) drawEmpty();
      return;
    }
    const shown = displayFrame(frame, time, controller.frames, controller.playing);
    const flat = camera === 'map';
    const entering = introduce && !glide;
    const progress = descent.docked ? approach : descent.progress;
    const near = approach === 1 && progress >= .6;
    const loads = near && showLoads && loadActions ? activeLoads(loadActions, time) : null;
    const squares = drawSurface();
    // Models drawn into the pitch follow the same moment; the 2D map keeps only the squares.
    marks?.update({clock: time, frames: controller.frames, selectedId: selected, reach: register?.reach,
      showPasses: showPasses && near && !flat, showReach: showReach && near && !flat, height: scene.groundHeight,
      duel: near && !flat ? duelMarks(shown) : null});
    // Written only on change: a new attribute value every frame would restyle the whole page.
    const marked = marks ? `passes:${marks.arcs.size} reach:${marks.reachAt ? 'on' : 'off'}` : '';
    if (stage.dataset.marks !== marked) stage.dataset.marks = marked;
    const drawn = scene.update({
      meta, frame: shown, selectedId: selected, view: flat && descent.docked ? '2d' : '3d', immersive: true,
      camera: flat ? undefined : entering ? 'broadcast' : camera, labels, glide, loads, insets: covered(),
      approach: progress, fromLibrary: approach < 1,
    });
    if (glide) introduce = false;
    const mode = drawn ? '3d' : 'map';
    if (stage.dataset.view !== mode) stage.dataset.view = mode;
    map.draw(shown, selected, !drawn, squares);
    showReadout(shown, drawn);
    if (stats && descent.docked) {
      if (panel === 'player') {
        analysis.update({matchId, meta, frame: shown, playerId: selected, onSelect: select, playing: controller.playing,
          load: loads?.get(selected) || null});
      } else if (panel === 'duel') duels.update(duelOpen ? time - duelOpen.offset : NaN);
      else live.update(time, frame, panel, {force: !controller.playing, player: selected});
    }
    if (stage.dataset.sample !== String(clockOf(frame))) {
      stage.dataset.sample = String(clockOf(frame));
      showLinks();
      notify();
    }
  }

  /** Coach labels for the open duel at this moment: who presses, who has the ball, and the cover point. */
  function duelMarks(shown) {
    if (!duelOpen || time < duelOpen.from - 500 || time > duelOpen.until + 500) return null;
    const b = duelOpen.bundle, row = focalAt(b.focal, time - duelOpen.offset);
    /** The player in the shown frame. */
    const at = id => shown.players?.find(p => p.player_id === id);
    const defender = at(b.actors.defender.player_id), carrier = at(b.actors.carrier.player_id);
    const labels = [];
    if (defender) {
      labels.push({x: defender.x, y: defender.y, colour: '#c39bff', text: row
        ? `${b.actors.defender.last_name || b.actors.defender.short_name}: ${row.goal_side ? 'goal-side' : 'beaten'}, `
          + `${row.distance_to_carrier_m.toFixed(1)} m away` : duelTitle({defender: b.actors.defender,
          carrier: b.actors.carrier, subtype: b.subtype})});
    }
    const name = b.actors.carrier.last_name || b.actors.carrier.short_name;
    if (carrier) labels.push({x: carrier.x, y: carrier.y, colour: '#f4f6ec', text: `${name} on the ball`});
    return {labels, cover: row?.cover_point || null};
  }

  /** Pixels of the pitch that the open panels hide on each side. */
  function covered() {
    const {clientWidth: width, clientHeight: height} = stage;
    const rail = document.fullscreenElement ? 0 : parseFloat(getComputedStyle(stage).getPropertyValue('--rail')) || 0;
    if (compact.matches) {
      const open = layers ? $('arenaLayers') : stats ? $('arenaDrawer') : null;
      return {left: rail, right: 0, top: Math.min(170, height * .2),
        bottom: open ? height - open.offsetTop - $('arenaLayers').parentElement.offsetTop : $('arenaPlay').closest('.arena-dock').offsetHeight};
    }
    return {left: rail + (layers ? $('arenaLayers').offsetWidth + 14 : 0), right: stats ? $('arenaDrawer').offsetWidth + 14 : 0,
      top: Math.min(70, height * .1), bottom: Math.min(124, width * .12)};
  }

  /** Show the empty stadium while the match loads, so the cover never waits on data. */
  function drawEmpty() {
    const drawn = scene.update({frame: {players: []}, immersive: true, camera: 'broadcast', labels: false, insets: covered(),
      approach: descent.docked ? 1 : descent.progress});
    stage.dataset.view = drawn ? '3d' : 'map';
  }

  /**
   * Lay the chosen surface over the grass. Squares ease between samples while playing.
   * Returns the coloured squares when the 2D map has to draw them.
   */
  function drawSurface() {
    const overhead = isOverhead();
    const shown = !threat || !descent.docked && descent.progress < .6 ? 'grass' : surface;
    const built = overhead ? 'grass' : shown;
    if (layerScene && (layerScene.mode !== built || layerScene.relief !== relief)) {
      layerScene.set(built, relief, !isReducedMotion());
    }
    if (shown === 'grass') return null;
    const control = alignedControl(feed.at(time), frame.ball);
    const cells = surfaceCells(shown, {surface: threat, control});
    if (!overhead && layerScene) {
      layerScene.draw(cells, performance.now(), isReducedMotion());
      if (layerScene.start != null && !morphFrame) {
        morphFrame = requestAnimationFrame(() => { morphFrame = 0; draw(); });
      }
    }
    const side = control && meta.teams.find(team => team.side === control.attacking_side);
    setText($('surfaceLegend').querySelector('p'), feed.failed ? 'The model did not answer. Trying again.'
      : !cells ? 'Waiting for ball position, possession and control at this moment.'
        : (side && shown === 'threat' ? `${side.short_name} in possession. ` : '')
          + LEGENDS[shown][relief && !overhead ? 'relief' : 'flat']);
    return overhead ? flatSquares(shown, cells, threat, live.colours) : null;
  }
  /** Whether the 2D map shows the match, by choice or because 3D is unavailable. */
  function isOverhead() { return camera === 'map' || !scene?.renderer; }

  /** Keep every exit on the source sample, player and match on screen. */
  function showLinks() {
    const {period, timestamp_ms: t} = frame, clock = clockOf(frame);
    $('arenaTwin').href = twinHash('twin', {match: matchId, period, t, player: selected});
    const tracking = labHash('tracking', {match: matchId, clock, player: selected});
    for (const link of sourceLinks) link.href = tracking;
    $('arenaPrev').disabled = !adjacentEpisode(episodes, clock, -1);
    $('arenaNext').disabled = !adjacentEpisode(episodes, clock, 1);
  }

  /** Update the clock, period and slider unless the user is moving that slider. */
  function showTime(at) {
    const moment = clockToMatch(at, meta?.periods || []);
    const label = moment ? `${clockLabel(moment.timestamp_ms)} ${moment.period}H` : '--:--';
    setText($('arenaClock'), label);
    if (!scrub) seek.value = String(at);
    seek.setAttribute('aria-valuetext', label);
    if (moment) $('arenaPeriod').value = String(moment.period);
  }

  /** Reflect loading and playback, start the clock, or settle on the exact source sample. */
  function showStatus() {
    const {playing, loading} = controller;
    const button = $('arenaPlay');
    button.dataset.playing = String(playing);
    button.setAttribute('aria-label', playing ? 'Pause' : 'Play');
    stage.setAttribute('aria-busy', String(loading || Boolean(scrub)));
    notify();
    if (!visible || !frame) return;
    if (playing && (reviewing || $('demands').open)) return controller.pause();
    if (playing) return run();
    if (loading || scrub) return;
    controller.time = time = clockOf(frame);
    showTime(time);
    draw();
    sync();
  }

  /** Put the current sample in the address bar without adding history entries. */
  function sync() {
    if (!visible || !frame || !meta) return;
    lastSync = performance.now();
    last = {match: matchId, period: frame.period, t: frame.timestamp_ms, player: selected,
      camera: camera === 'broadcast' ? null : camera, layer: surface === 'grass' ? null : surface,
      relief: relief && surface !== 'grass' ? 1 : null};
    if (!reviewing && descent.docked && (!location.hash || location.hash.startsWith('#/arena')
      || location.hash === '#/insights')) history.replaceState(null, '', arenaHash(last));
  }

  // ---------- clock ----------
  /** Advance and draw one display frame, from the browser or the headset loop. */
  function tick(now) {
    const elapsed = now - lastTick;
    lastTick = now;
    if (!controller.playing || elapsed <= 0) return;
    scene?.easeLoad(elapsed);
    const before = time;
    controller.advance(elapsed);
    // The jump back is asynchronous: end only once the playhead has reached the action.
    if (replay && time >= replay.from && time < replay.until) replay.started = true;
    if (replay?.started && time >= replay.until) endReplay();
    if (duelOpen && time >= duelOpen.from && time < duelOpen.until) duelOpen.started = true;
    if (duelOpen?.started && time >= duelOpen.until) { duelOpen.started = false; controller.pause(); }
    if (time !== before) draw(isReducedMotion() ? 0 : Math.min(elapsed, 100));
    if (now - lastSync > URL_INTERVAL_MS) sync();
  }
  /** Keep a single browser loop while playing. A headset session supplies its own frames. */
  function run() {
    if (ticking || presenting || !onScreen) return;
    lastTick = performance.now();
    /** Request the next frame only while this view is still playing. */
    const loop = now => {
      ticking = 0;
      if (!visible || presenting || !onScreen || !controller.playing) return;
      if (now - lastTick >= FRAME_MS) tick(now);
      ticking = requestAnimationFrame(loop);
    };
    ticking = requestAnimationFrame(loop);
  }
  /** Jump to a playback clock, replacing a previous error. */
  function jump(clock, playing = controller.playing) {
    if (!meta) return;
    clearFailure();
    introduce = false;
    void controller.seek(clock, {resume: playing});
  }
  /** Pause and move by whole tracking samples. */
  function step(samples) {
    if (!frame) return;
    const index = frameAt(controller.frames, time) + samples;
    const next = controller.frames[index];
    jump(next ? clockOf(next) : time + samples * 100, false);
  }
  /** Start or stop the replay. */
  function toggle() {
    if (!frame) return;
    clearFailure();
    controller.toggle();
  }

  // ---------- selection ----------
  /** Store a player and mirror the choice in the menu. */
  function choose(id) {
    selected = id;
    if (frame) showLinks();
    const player = meta?.players.find(p => p.player_id === id);
    const team = player && meta.teams.find(t => t.team_id === player.team_id);
    $('arenaPlayer').value = id == null ? '' : String(id);
    $('arenaPlayer').innerHTML = player ? `${badge(team?.team_id, team?.name || '')}<span>${escapeHtml(
      `${player.number ?? '–'} ${playerName(player)}`)}</span>` : 'Choose a player';
    $('arenaPlayer').setAttribute('aria-label', player ? `Player: ${playerName(player)}. Choose another player`
      : 'Choose a player');
    for (const button of $('arenaPlayerMenu').querySelectorAll('[data-pick]')) {
      if (Number(button.dataset.pick) === id) button.setAttribute('aria-current', 'true');
      else button.removeAttribute('aria-current');
    }
  }
  /** Become another player from the pitch, the map or the menu. */
  function select(id) {
    choose(id);
    if (stats && panel === 'match') showPanel('player');
    else draw();
    sync();
  }
  /** Mark the active camera button. */
  function showCamera() {
    for (const button of view.querySelectorAll('[data-camera]')) {
      button.setAttribute('aria-pressed', String(button.dataset.camera === camera));
    }
  }
  /**
   * Replay one flagged action: behind the player, at half speed, from 1.5 s before to 1.2 s after, then pause and
   * restore the speed and camera the viewer had.
   */
  function replayAction(action) {
    if (!action || !meta) return;
    const from = Math.max(meta.min_clock_ms, action.start_clock_ms - 1500);
    replay = {from, until: action.end_clock_ms + 1200, started: false, speed: controller.speed,
      camera: replay?.camera ?? camera};
    controller.speed = .5;
    $('arenaRate').value = '0.5';
    choose(action.player_id);
    if (scene?.renderer && camera !== 'chase') setCamera('chase');
    announce(`Replaying ${loadLabel(action).toLowerCase()} at half speed.`);
    jump(from, true);
  }
  /** End a replay at its last frame. */
  function endReplay() {
    if (!replay) return;
    controller.speed = replay.speed;
    $('arenaRate').value = String(replay.speed);
    const back = replay.camera;
    replay = null;
    controller.pause();
    if (back !== camera) setCamera(back);
  }
  /** Change perspective, or return to it after a manual orbit. */
  function setCamera(next) {
    camera = next;
    cameraBefore = null;
    introduce = false;
    if (scene) scene.requestedCamera = null;
    showCamera();
    showSurface();
    draw();
    sync();
  }
  /** Jump to the next or previous engagement and take the defender's place. */
  function duel(direction) {
    const episode = frame && adjacentEpisode(episodes, clockOf(frame), direction);
    if (!episode) return;
    void openDuel(episode.episode_id);
    announce(episodeHeadline(episode));
  }
  /**
   * Open one duel: its explanation in the Duels tab, the camera behind the defender, the replay from 3 s before
   * to the end of the duel, then a pause.
   */
  async function openDuel(id) {
    const episode = episodes.find(e => e.episode_id === id);
    if (!episode || !meta) return;
    const request = ++duelRequest, match = matchId;
    if (episode.defender?.player_id != null) choose(episode.defender.player_id);
    if (scene?.renderer && camera !== 'chase') setCamera('chase');
    showPanel('duel');
    if (!stats) { stats = true; showPanels(); }
    try {
      const bundle = await api.episode(match, id);
      if (request !== duelRequest || match !== matchId || bundle.status !== 'available') return;
      const offset = bundle.anchor_clock_ms - bundle.anchor_timestamp_ms;
      duelOpen = {bundle, offset, from: bundle.window.start_ms + offset, until: bundle.window.end_ms + offset,
        started: false};
      duels.show(bundle, episode);
      jump(duelOpen.from, true);
    } catch (error) {
      announce(`The duel could not be opened. ${error.message}`);
    }
  }
  /** Open or close the two side panels. On a narrow screen only one is open, so the pitch stays visible. */
  function showPanels() {
    for (const [id, toggle, body, open] of [['arenaLayers', 'layersToggle', 'layersBody', layers],
      ['arenaDrawer', 'arenaStats', 'drawerBody', stats]]) {
      $(id).dataset.open = String(open);
      $(toggle).setAttribute('aria-expanded', String(open));
      $(body).hidden = !open;
    }
    stage.dataset.layers = String(layers);
    stage.dataset.analysis = String(stats);
    if (!stats || panel !== 'player') analysis.clear();
    draw();
  }
  /** Show one tab of the live drawer. */
  function showPanel(next) {
    panel = next;
    for (const tab of view.querySelectorAll('[data-panel]')) {
      const chosen = tab.dataset.panel === panel;
      tab.setAttribute('aria-selected', String(chosen));
      tab.tabIndex = chosen ? 0 : -1;
      $(tab.getAttribute('aria-controls')).hidden = !chosen;
    }
    showPanels();
  }
  /** Replace the grass with a model, from a camera that can see it, and give the camera back with the grass. */
  function setSurface(next, shape = relief) {
    surface = next;
    relief = shape;
    const blind = relief ? ['chase', 'player', 'map'] : ['chase', 'player'];
    if (surface !== 'grass' && blind.includes(camera) && scene?.renderer) {
      const before = camera;
      setCamera('broadcast');
      cameraBefore = before;
    } else if (surface === 'grass' && cameraBefore) setCamera(cameraBefore);
    showSurface();
    draw();
    sync();
  }
  /** Mirror the surface choice in the menu and describe its colours. */
  function showSurface() {
    for (const input of view.querySelectorAll('[name="surface"]')) input.checked = input.value === surface;
    for (const button of view.querySelectorAll('[data-relief]')) {
      button.setAttribute('aria-pressed', String(surface !== 'grass' && String(relief && !isOverhead()) === button.dataset.relief));
    }
    stage.dataset.surface = surface;
    const legend = $('surfaceLegend'), [low, high] = legend.querySelector('.legend-ends').children;
    legend.hidden = surface === 'grass';
    if (surface === 'grass') return;
    /** Short team name by side. */
    const name = side => meta?.teams.find(team => team.side === side)?.short_name || side;
    const {home = '#69b9ef', away = '#f4f6ec'} = live.colours;
    legend.querySelector('.legend-bar').style.background = surface === 'threat' ? threatGradient()
      : `linear-gradient(90deg, ${home}, #0d3a2c, ${away})`;
    low.textContent = surface === 'threat' ? LEGENDS.threat.low : name('home');
    high.textContent = surface === 'threat' ? LEGENDS.threat.high : name('away');
    setText(legend.querySelector('p'), LEGENDS[surface][relief && !isOverhead() ? 'relief' : 'flat']);
  }

  /** Follow the scroll: fly the camera, and report when the reader lands on the pitch or leaves it. */
  function onMove(progress, docked) {
    const place = docked ? 'arena' : 'insights';
    if (docked) arriving = false;
    if (!reviewing && stage.dataset.place !== place) {
      stage.dataset.place = place;
      if (!arriving) {
        onPlace(place);
        if (docked) sync();
        else if (frame) history.replaceState(null, '', '#/insights');
      }
    }
    draw();
  }
  /** Rest while the reader is in the findings, then continue from the same moment. */
  function setOnScreen(value) {
    if (value === onScreen) return;
    onScreen = value;
    if (!onScreen) {
      suspended = controller.playing;
      if (suspended) controller.pause();
    } else {
      if (suspended && visible) controller.toggle();
      suspended = false;
      draw();
    }
  }

  /** Mark goals and high body loads on the timeline. */
  function drawMarks() {
    const canvas = $('arenaMarks'), {width, height} = canvas.getBoundingClientRect();
    if (!meta || !width) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const c = canvas.getContext('2d'), span = meta.max_clock_ms - meta.min_clock_ms;
    /** One mark centred on its moment, inset by half the slider thumb. */
    const mark = (clock, colour, size, tall) => {
      c.fillStyle = colour;
      c.fillRect((8 + (clock - meta.min_clock_ms) / span * (width - 16) - size / 2) * ratio,
        (height / 2 + 12 - tall) * ratio, size * ratio, tall * ratio);
    };
    for (const action of loadActions || []) if (action.level === 'high') mark(action.start_clock_ms, '#ff5a47', 1, 5);
    for (const goal of goals) mark(goal, '#ffd23f', 3, 24);
  }

  // ---------- loading ----------
  /** A club badge from the optional local assets, with the neutral badge when the club has none. */
  const badge = (teamId, name) => `<img class="badge" src="${teamLogo(teamId)}" alt=""
    width="24" height="24" loading="lazy" data-fallback="/assets/common/fallback-team.svg" title="${escapeHtml(name)}">`;
  /** Distinguish the final result in the fixture picker from the score at the replay clock. */
  const result = m => m.home_score == null || m.away_score == null ? null
    : `${Number(m.home_score)}–${Number(m.away_score)}`;
  /** Both badges and both names of one match. */
  const matchLine = m => `${badge(m.home_team_id, m.home_team_name)}<span>${escapeHtml(m.home_team_name)}</span>
    <b>${result(m) ? `FT ${result(m)}` : 'v'}</b>
    <span>${escapeHtml(m.away_team_name)}</span>${badge(m.away_team_id, m.away_team_name)}`;
  /** One entry of the match menu. */
  const matchChoice = (m, current) => `<button type="button" data-match="${Number(m.match_id)}"
    ${current ? 'aria-current="true"' : ''}>${matchLine(m)}</button>`;
  /** Fill the menus from provider metadata. */
  function showMatch() {
    $('arenaModels').href = labHash('models', {match: matchId});
    $('arenaMatchMenu').innerHTML = matches.map(m => matchChoice(m, m.match_id === matchId)).join('');
    const chosen = matches.find(m => m.match_id === matchId);
    $('arenaMatch').innerHTML = chosen ? matchLine(chosen) : 'Choose a match';
    const score = chosen && result(chosen) ? ` Full time ${result(chosen)}.` : '';
    $('arenaMatch').setAttribute('aria-label', chosen
      ? `${chosen.home_team_name} against ${chosen.away_team_name}.${score} Choose another match` : 'Choose a match');
    // One section per team, home first, each opened or closed by its badge and name.
    $('arenaPlayerMenu').innerHTML = [...meta.teams].sort((a, b) => Number(b.side === 'home') - Number(a.side === 'home'))
      .map(team => `<details open><summary>${badge(team.team_id, team.name)}<span>${escapeHtml(team.name
        || team.short_name)}</span></summary><div class="player-pick-list">${meta.players
        .filter(p => p.team_id === team.team_id).sort((a, b) => (a.number ?? 999) - (b.number ?? 999))
        .map(p => `<button type="button" data-pick="${Number(p.player_id)}"><b>${escapeHtml(String(p.number ?? '–'))}</b>
          <span>${escapeHtml(playerName(p))}</span><small>${escapeHtml(p.position_name || '')}</small></button>`)
        .join('')}</div></details>`).join('');
    $('arenaPeriod').innerHTML = meta.periods
      .map(p => `<option value="${Number(p.period)}">${escapeHtml(periodLabel(p.period))}</option>`).join('');
    seek.min = String(meta.min_clock_ms);
    seek.max = String(meta.max_clock_ms);
  }

  /** Load one match and open it at the linked sample, or in play at its first inspectable engagement. */
  async function load(params) {
    const current = ++revision;
    release();
    clearFailure();
    openScene();
    notify();
    stage.setAttribute('aria-busy', 'true');
    try {
      const available = matches || await withDeadline(api.matches());
      if (current !== revision) return;
      if (!available.length) throw new Error('No processed match is available. Run the data pipeline first.');
      matches = available;
      const known = matches.some(m => m.match_id === params.match);
      const id = known ? params.match : matches[0].match_id;
      const [info, listing] = await withDeadline(
        Promise.all([api.meta(id), api.episodes(id).catch(() => null)]));
      if (current !== revision) return;
      if (!info.periods?.length) throw new Error('This match has no tracking periods.');
      meta = info;
      matchId = id;
      episodes = [...listing?.episodes || []].sort((a, b) => a.anchor_clock_ms - b.anchor_clock_ms);
      const moment = openingMoment(meta, episodes, known ? params : {});
      const playing = !moment.linked && !isReducedMotion();
      showMatch();
      choose(meta.players.some(p => p.player_id === moment.player) ? moment.player : null);
      camera = !scene.renderer ? 'map' : Object.hasOwn(CAMERA_COPY, params.camera) ? params.camera : 'broadcast';
      cameraBefore = null;
      introduce = playing && camera === 'chase';
      surface = SURFACES.includes(params.layer) ? params.layer : 'grass';
      relief = params.relief === 1;
      showCamera();
      map.setMeta(meta);
      live.setMatch(meta, null, null);
      feed.reset(id, meta.min_clock_ms, meta.max_clock_ms);
      showSurface();
      void loadLayers(id, current);
      for (const button of view.querySelectorAll('[data-camera]:not([data-camera="map"])')) {
        button.disabled = !scene.renderer;
      }
      controller.reset(id, meta.min_clock_ms, meta.max_clock_ms);
      if (params.match != null && !known) announce(`Match ${params.match} is not available. Showing another match.`);
      else if (!listing) announce('Engagements could not be loaded. The replay still works.');
      const entry = window.posePackage?.entry;
      const fly = entry && playing && scene.renderer && camera === 'broadcast';
      approach = fly ? 0 : 1;
      await controller.seek(moment.clock, {resume: playing && !entry});
      if (current !== revision || !entry) return;
      if (!frame || failure) return entry.finish();
      /** Compose one camera move while the match clock holds its selected starting sample. */
      function flyIn(t, elapsed) {
        if (isReducedMotion()) return entry.finish();
        if (scene.quality > .65) scene.easeLoad(elapsed);
        approach = t * t * (3 - 2 * t);
        draw();
      }
      await entry.reveal(fly && stage.dataset.view === '3d' ? flyIn : null);
      if (current !== revision) return;
      approach = 1;
      draw();
      if (playing && !isReducedMotion() && !reviewing) controller.toggle();
    } catch (error) {
      if (current !== revision) return;
      stage.setAttribute('aria-busy', 'false');
      fail(`The match could not be opened. ${error.message}`, () => void load(params));
    }
  }

  /** Name how far each model has been checked, next to its switch and in the model dialog. */
  function showEvidence() {
    const cards = register?.models || [];
    for (const tag of view.querySelectorAll('[data-evidence]')) {
      const card = cards.find(item => item.id === tag.dataset.evidence);
      tag.textContent = window.posePackage?.demo && card?.id === 'pass_threat'
        ? 'simulated value' : card?.evidence || '';
      tag.dataset.level = card ? evidenceLevel(card) : '';
    }
    $('modelList').innerHTML = modelCardsHtml(cards);
  }

  /** Add the pitch surface, the body-load actions and the live ledger. The replay works without them. */
  async function loadLayers(id, current) {
    const [grid, body, ledger, moves, cards, clusters] = await Promise.all([
      threat || api.threatSurface().catch(() => null),
      api.bodyLoad(id).catch(() => null),
      api.liveMatch(id).catch(() => null),
      api.passes(id).catch(() => null),
      register || api.models().catch(() => null),
      api.duelClusters(id).catch(() => null),
    ]);
    if (current !== revision) return;
    passes = moves;
    register = cards;
    groups = clusters;
    duels.setMatch(meta, episodes, groups);
    showEvidence();
    if (scene?.renderer) {
      marks ??= new ModelMarks(scene);
      marks.setPasses(passes);
      scene.overlay = (context, project, occupied) => marks?.paint(context, project, occupied);
    }
    $('layerPasses').disabled = !passes?.passes?.length;
    $('layerReach').disabled = !register?.reach;
    threat = grid;
    loadActions = body?.actions || null;
    goals = (ledger?.ticks || []).filter(tick => tick[1] === 'goal').map(tick => tick[0]);
    live.setMatch(meta, ledger, body);
    if (threat && scene?.renderer) {
      layerScene = new PitchLayers(scene, threat);
      layerScene.fit(meta.pitch_length || 105, meta.pitch_width || 68, live.colours);
    }
    for (const input of view.querySelectorAll('[name="surface"]:not([value="grass"]), [data-relief]')) {
      input.disabled = !threat || input.dataset.relief === 'true' && !layerScene;
    }
    $('layerLoad').disabled = !loadActions;
    if (!threat) surface = 'grass';
    showSurface();
    drawMarks();
    draw();
  }

  /** Build the stadium before any data arrives. */
  function openScene() {
    scene ??= new Match3D(pitch, select);
    draw();
  }

  /** Whether a link points at what is already on the pitch, for example a card for the match that is playing. */
  function isShown(params) {
    return meta != null && params.match === matchId && (params.t == null
      || frame && params.period === frame.period && params.t === frame.timestamp_ms && params.player === selected);
  }

  /** Stop playback and free the scene, cached frames, pending requests and model output. */
  function release() {
    cancelAnimationFrame(ticking);
    cancelAnimationFrame(morphFrame);
    morphFrame = 0;
    clearTimeout(scrub);
    ticking = scrub = 0;
    meta = frame = selected = null;
    episodes = [];
    controller.reset(null, 0, 0);
    analysis.clear();
    live.clear();
    feed.reset(null, 0, 0);
    loadActions = null;
    goals = [];
    layerScene?.dispose();
    layerScene = null;
    marks?.dispose();
    marks = passes = null;
    duelOpen = null;
    duelRequest++;
    if (scene) scene.overlay = null;
    scene?.dispose();
    scene = null;
    delete stage.dataset.sample;
    pitch.getContext('2d')?.clearRect(0, 0, pitch.width, pitch.height);
  }

  /** Bring the selected player's pose into view without changing camera or clock. */
  function inspectPlayer() {
    stats = true;
    if (compact.matches) layers = false;
    showPanel('player');
    $('arenaAnalysis').querySelector('[data-hud-mode="body"]').click();
    $('tabPlayer').focus({preventScroll: true});
  }
  $('arenaPose').addEventListener('click', inspectPlayer);
  $('arenaDemand').addEventListener('click', () => {
    if (!meta || !frame) return announce('Waiting for the match.');
    duelRequest++;
    controller.pause();
    void demands.open(matchId, meta, selected);
  });

  // ---------- events ----------
  $('arenaPlay').addEventListener('click', toggle);
  $('arenaBack').addEventListener('click', () => step(-1));
  $('arenaForward').addEventListener('click', () => step(1));
  $('arenaPrev').addEventListener('click', () => duel(-1));
  $('arenaNext').addEventListener('click', () => duel(1));
  $('arenaRate').addEventListener('change', event => { controller.speed = Number(event.target.value); });
  $('arenaPeriod').addEventListener('change', event => {
    const period = meta?.periods.find(p => p.period === Number(event.target.value));
    if (period) jump(period.clock_start_ms);
  });
  // A missing badge falls back to the neutral one; error events do not bubble, so listen while capturing.
  view.addEventListener('error', event => {
    const image = event.target;
    const fallback = image instanceof HTMLImageElement ? image.dataset.fallback : null;
    if (fallback && image.src !== location.origin + fallback) image.src = fallback;
  }, true);
  // Open the menu under its button (anchor positioning is not yet available in every browser).
  $('arenaMatchMenu').addEventListener('toggle', event => {
    if (event.newState !== 'open') return;
    const box = $('arenaMatch').getBoundingClientRect(), menu = $('arenaMatchMenu');
    menu.style.left = `${Math.max(12, Math.min(box.left, innerWidth - menu.offsetWidth - 12))}px`;
    menu.style.top = `${box.bottom + 6}px`;
    menu.querySelector('[aria-current]')?.focus();
  });
  $('arenaMatchMenu').addEventListener('click', event => {
    const choice = event.target.closest('[data-match]');
    if (!choice) return;
    $('arenaMatchMenu').hidePopover();
    if (Number(choice.dataset.match) !== matchId) void load({match: Number(choice.dataset.match)});
  });
  $('arenaPlayerMenu').addEventListener('click', event => {
    const pick = event.target.closest('[data-pick]');
    if (!pick) return;
    $('arenaPlayerMenu').hidePopover();
    select(Number(pick.dataset.pick));
  });
  $('arenaPlayerMenu').addEventListener('toggle', event => {
    if (event.newState !== 'open') return;
    const box = $('arenaPlayer').getBoundingClientRect(), menu = $('arenaPlayerMenu');
    menu.style.left = `${Math.max(12, Math.min(box.left, innerWidth - menu.offsetWidth - 12))}px`;
    menu.style.top = `${box.bottom + 6}px`;
    menu.querySelector('[aria-current]')?.focus();
  });
  $('arenaRetry').addEventListener('click', () => {
    const retry = failure;
    clearFailure();
    retry?.();
  });
  seek.addEventListener('input', () => {
    if (!meta) return;
    if (!scrub) resume = controller.playing;
    clearTimeout(scrub);
    stage.setAttribute('aria-busy', 'true');
    const target = Number(seek.value);
    scrub = setTimeout(() => { scrub = 0; jump(target, resume); }, 120);
    controller.playing = false;
    showTime(target);
  });
  for (const button of view.querySelectorAll('[data-camera]')) {
    button.addEventListener('click', () => setCamera(button.dataset.camera));
  }
  pitch.addEventListener('camerafree', () => {
    camera = 'broadcast';
    if (scene) scene.requestedCamera = camera;
    showCamera();
    if (!scene?.updating && frame) {
      setText($('arenaCameraInfo'), CAMERA_COPY.broadcast);
      sync();
    }
  });
  $('arenaLabels').addEventListener('change', event => { labels = event.target.checked; draw(); });
  $('layerLoad').addEventListener('change', event => { showLoads = event.target.checked; draw(); });
  $('layerPasses').addEventListener('change', event => { showPasses = event.target.checked; draw(); });
  $('layerReach').addEventListener('change', event => { showReach = event.target.checked; draw(); });
  $('modelsOpen').addEventListener('click', () => $('modelDialog').showModal());
  $('modelsClose').addEventListener('click', () => $('modelDialog').close());
  for (const input of view.querySelectorAll('[name="surface"]')) {
    input.addEventListener('change', () => setSurface(input.value));
  }
  // Asking for the relief without a model on the pitch means the threat model.
  for (const button of view.querySelectorAll('[data-relief]')) {
    button.addEventListener('click', () =>
      setSurface(surface === 'grass' ? 'threat' : surface, button.dataset.relief === 'true'));
  }
  $('layersToggle').addEventListener('click', () => {
    layers = !layers;
    if (layers && compact.matches) stats = false;
    showPanels();
  });
  $('arenaStats').addEventListener('click', () => {
    stats = !stats;
    if (stats && compact.matches) layers = false;
    showPanels();
  });
  const tabs = [...view.querySelectorAll('[data-panel]')];
  for (const tab of tabs) {
    tab.addEventListener('click', () => showPanel(tab.dataset.panel));
    tab.addEventListener('keydown', event => {
      const move = {ArrowRight: 1, ArrowLeft: -1}[event.key];
      const next = move ? tabs[(tabs.indexOf(tab) + move + tabs.length) % tabs.length]
        : event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1) : null;
      if (!next) return;
      event.preventDefault();
      event.stopPropagation();
      showPanel(next.dataset.panel);
      next.focus();
    });
  }
  $('coverEnter').addEventListener('click', () => {
    descent.go(true);
    pitch.focus({preventScroll: true});
  });
  new IntersectionObserver(entries => setOnScreen(entries.at(-1).isIntersecting), {threshold: .12}).observe(stage);

  const full = $('arenaFull');
  full.hidden = !document.fullscreenEnabled;
  /** Enter or leave full screen on the whole stage, keeping its controls. */
  function toggleFull() {
    const change = document.fullscreenElement ? document.exitFullscreen() : stage.requestFullscreen();
    change.catch(error => announce(`Full screen is unavailable. ${error.message}`));
  }
  full.addEventListener('click', toggleFull);
  document.addEventListener('fullscreenchange', () => {
    const active = document.fullscreenElement === stage;
    full.setAttribute('aria-label', active ? 'Leave full screen' : 'Enter full screen');
    // The page shrinks behind a full-screen stage, so it has to be put back on the pitch afterwards.
    if (!active && visible) descent.go(true, {instant: true});
  });

  navigator.xr?.isSessionSupported?.('immersive-vr').then(ok => { $('arenaVR').hidden = !ok; }, () => {});
  $('arenaVR').addEventListener('click', () => {
    void scene?.enterVR(tick).catch(error => announce(error.message));
  });
  pitch.addEventListener('vrchange', event => {
    presenting = event.detail.active;
    lastTick = performance.now();
    if (!presenting && controller.playing) run();
  });
  pitch.addEventListener('vrselect', toggle);

  // The pitch owns arrow keys only in Orbit, where they turn the camera. Elsewhere they step through samples.
  document.addEventListener('keydown', event => {
    if (window.posePackage?.entry || reviewing || !visible || !frame || !descent.docked || !onScreen) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const {target, key} = event;
    if (document.querySelector('dialog[open]') || target.closest?.('input, select, textarea, [role="slider"], [role="tab"], .hud-map')) return;
    const arrow = key === 'ArrowLeft' ? -1 : key === 'ArrowRight' ? 1 : 0;
    if (arrow && !(target === pitch && camera === 'broadcast')) step(arrow * (event.shiftKey ? 10 : 1));
    else if (key === ' ' && !target.closest?.('button, a, summary')) toggle();
    else if (key.toLowerCase() === 'f' && !full.hidden) toggleFull();
    else if (key === 'Home' && target === pitch) setCamera(camera);
    else return;
    event.preventDefault();
    event.stopPropagation();
  }, {capture: true});
  new ResizeObserver(() => { draw(); drawMarks(); }).observe(stage);
  showPanels();
  showSurface();

  return {
    /**
     * Open the cover (`insights`) or land on the pitch (`arena`). Moving between them keeps the running match;
     * a link to another match or moment loads or seeks it.
     */
    open(route, {instant = false} = {}) {
      const landing = route.view === 'arena', entering = !visible;
      const fromReport = reviewing;
      reviewing = false;
      visible = true;
      arriving = landing;
      const linked = landing && route.params.match != null;
      const params = linked ? route.params : last || {};
      if (entering) openScene();
      descent.setActive(true);
      descent.go(landing, {instant: instant || entering});
      if (!landing && !location.hash) descent.enter();
      if (entering || failure) void load(params);
      else if (linked && !isShown(params)) {
        // Applying a different sample from a report should keep the existing scene and layers.
        const moment = fromReport && meta && matchId === params.match && !params.camera && !params.layer
          ? openingMoment(meta, episodes, params) : null;
        if (moment?.linked) {
          endReplay();
          if (duelOpen) duelOpen.started = false;
          if (meta.players.some(p => p.player_id === moment.player)) choose(moment.player);
          jump(moment.clock, false);
        } else void load(params);
      } else if (landing) sync();
    },
    /** Freeze the match under an analysis sheet without losing the camera or overwriting its route. */
    review() {
      reviewing = true;
      duelRequest++;
      if (controller.playing) controller.pause();
      const fixture = matches?.find(m => m.match_id === matchId);
      $('reportFixture').textContent = fixture
        ? `${fixture.home_team_name}  ·  ${fixture.away_team_name}` : 'Match analysis';
    },
    /** Recompute the flight when the motion preference changes. */
    setReducedMotion() { if (visible) descent.refresh(); },
    /** Leave the pitch and release everything it loaded. */
    close() {
      if (!visible) return;
      visible = false;
      approach = 1;
      window.posePackage?.entry?.finish();
      $('demands').close();
      descent.setActive(false);
      revision++;
      if (document.fullscreenElement === stage) void document.exitFullscreen();
      release();
      clearFailure();
    },
  };
}
