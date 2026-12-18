/* Pose2Pitch shell (ux_v3): the match page (cover, pitch and findings), Studio, Twin and Lab with hash routing.
   The match page, the Twin and the full-match workspace load when first opened. */
import {parseRoute, readMoment, studioHash} from './router.js';
import {createStudio} from './studio.js';
import {createInsights} from './insights.js';
import {attachMatchPickers} from './match-picker.js';
import {createLab} from './lab.js';

const root = document.documentElement;
const TITLES = {insights: 'Step inside the match', arena: 'Match in 3D', studio: 'Tactical board', twin: 'Defensive Twin',
  lab: 'Research Lab', data: 'Data Explorer', findings: 'Findings'};
// Both routes are places on the same page.
const HOME = ['insights', 'arena'];
// Direct links to a standalone analysis retain contextual navigation.
const RESEARCH = ['findings', 'twin', 'lab', 'data'];
const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');

/** Saved motion preference from localStorage; null when unset or storage is unavailable. */
function storedMotion() {
  try { return localStorage.getItem('p2p-motion'); } catch (_) { return null; }
}
/** Whether motion is reduced: the explicit data-motion setting if any, else the prefers-reduced-motion query. */
function isReducedMotion() {
  const stored = root.dataset.motion;
  return stored ? stored === 'reduced' : Boolean(media?.matches);
}
/** Set or clear the data-motion preference and sync the toggle button and Match Studio. */
function applyMotion(value) {
  if (value) root.dataset.motion = value; else delete root.dataset.motion;
  const reduced = isReducedMotion();
  const button = document.getElementById('motionToggle');
  button.setAttribute('aria-pressed', String(reduced));
  button.querySelector('span').textContent = reduced ? 'Motion off' : 'Motion on';
  studio?.setReducedMotion(reduced);
  arena?.setReducedMotion();
}

let current = null;
let twin = null;
let twinModule = null;
let arena = null;
let arenaModule = null;

/** Mark where the reader is, in the navigation, the title and the page state. */
function showPlace(view) {
  const research = RESEARCH.includes(view);
  const sectionName = parseRoute(location.hash).section;
  const active = view === 'findings' ? 'models' : view === 'data' ? 'source' : view === 'lab'
    ? ({replay: 'pose', tracking: 'source', events: 'source'}[sectionName] || sectionName) : view;
  for (const link of document.querySelectorAll('.p2p-nav a, #mobileMenu a')) {
    const here = link.dataset.route === active;
    if (here) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  }
  // The tab of a Lab section is named by its path, for example lab/demand.
  const section = location.hash.replace(/^#\//, '').split('?')[0].split('/').slice(0, 2).join('/');
  for (const tab of document.querySelectorAll('#researchTabs a')) {
    const names = tab.dataset.tab.split(' ');
    if (names.includes(section) || names.includes(view) && view !== 'lab') tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
  document.getElementById('researchTabs').hidden = !research || report.open;
  const title = report.open && view === 'lab' ? {tracking: 'Tracking', events: 'Events',
    models: 'Models and evidence'}[sectionName] : TITLES[view];
  document.title = `${title} · Pose2Pitch`;
  root.dataset.view = view;
}

/** Scrolling moves between the cover and the pitch without a navigation, so the route follows the reader. */
function onPlace(view) {
  if (!current || !HOME.includes(current.view)) return;
  current = {...current, view};
  showPlace(view);
}

/** Load the 3D match view on first use and ignore it if the user has already moved on. */
async function openArena(route, options) {
  try {
    arenaModule ??= import('./arena.js');
    const {createArena} = await arenaModule;
    if (current !== route) return;
    arena ??= createArena({isReducedMotion, onPlace});
    arena.open(route, options);
    delete root.dataset.entering;
  } catch (error) {
    delete root.dataset.entering;
    window.posePackage?.entry?.finish();
    arenaModule = null;
    const alert = document.getElementById('arenaError');
    alert.firstElementChild.textContent = `The match could not be loaded. ${error.message}`;
    alert.hidden = false;
  }
}

/** Load the analytical workspace only when a Twin or Data Explorer route needs it. */
async function openTwin(route) {
  try {
    twinModule ??= import('./defensive-twin.js');
    const {createDefensiveTwin} = await twinModule;
    if (current !== route) return;
    twin ??= createDefensiveTwin({isReducedMotion});
    twin.open(route);
  } catch (error) {
    twinModule = null;
    document.getElementById('twinStatus').textContent = error.message;
  }
}
/** Keep the Studio entry links on the last visited episode and analysis step. */
function rememberStudio(route) {
  if (route.view !== 'studio' || !route.matchId || !route.episodeId) return;
  const href = studioHash(route.matchId, route.episodeId, route.step, readMoment(route.params.t));
  for (const link of document.querySelectorAll('a[data-route="studio"]')) link.href = href;
}
/** Go to a hash route; replace rewrites history (re-routing unless silent) and an unchanged hash re-runs the router. */
function navigate(hash, {replace = false, silent = false} = {}) {
  if (replace) {
    history.replaceState(null, '', hash);
    if (silent) rememberStudio(parseRoute(hash)); else handleRoute();
  } else if (location.hash === hash) handleRoute();
  else location.hash = hash;
}

const studio = createStudio({isReducedMotion, navigate});
const insights = createInsights({navigate});
const lab = createLab();
const mobileMenu = document.getElementById('mobileMenu');
document.querySelector('.skip-link').addEventListener('click', event => {
  event.preventDefault();
  document.getElementById('main').focus();
});
/** Close native navigation and synchronize its disclosure state before asynchronous close events are delivered. */
function closeMenu() {
  document.getElementById('menuToggle').setAttribute('aria-expanded', 'false');
  if (mobileMenu.open) mobileMenu.close();
}
document.getElementById('menuToggle').addEventListener('click', () => {
  mobileMenu.showModal();
  document.getElementById('menuToggle').setAttribute('aria-expanded', 'true');
});
document.getElementById('menuClose').addEventListener('click', closeMenu);
mobileMenu.addEventListener('cancel', event => { event.preventDefault(); closeMenu(); });
mobileMenu.addEventListener('close', () => {
  document.getElementById('menuToggle').setAttribute('aria-expanded', 'false');
});
mobileMenu.addEventListener('click', event => { if (event.target.closest('a')) closeMenu(); });

const report = document.getElementById('matchReport');
const main = document.getElementById('main');
/** Return to the suspended match. The arena preserves the camera and selected layers. */
function backToPitch() {
  navigate('#/arena', {replace: true});
}
document.getElementById('reportClose').addEventListener('click', backToPitch);
report.addEventListener('cancel', event => { event.preventDefault(); backToPitch(); });
document.addEventListener('click', event => {
  const link = event.target.closest('a[data-route]');
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const tool = link.dataset.route;
  if (current?.view !== 'arena') return;
  if (['pose', 'demand', 'twin', 'models'].includes(tool)) {
    event.preventDefault();
    document.getElementById({pose: 'arenaPose', demand: 'arenaDemand', twin: 'arenaTwin',
      models: 'arenaModels'}[tool]).click();
  }
});

/** Put detailed tools over the frozen pitch. Standalone deep links use the same DOM and controllers. */
function placeReport(route, usesTwin) {
  const inside = Boolean(arena && current?.view === 'arena') || report.open;
  const supported = usesTwin || route.view === 'findings'
    || route.view === 'lab' && ['models', 'events', 'tracking'].includes(route.section);
  const overlay = inside && supported;
  const previous = report.querySelector('.route-view');
  if (previous) main.append(previous);
  if (overlay) {
    arena?.review();
    const id = usesTwin ? 'twinView' : route.view === 'lab' ? 'labView' : 'insightsView';
    report.append(document.getElementById(id));
    document.getElementById('reportFindings').hidden = route.section !== 'models';
    if (!report.open) report.showModal();
    report.scrollTop = 0;
  } else if (report.open) report.close();
  return overlay;
}

/** Render the current hash route: toggle sections and nav, set the title, open or close Studio, Insights and Lab. */
function handleRoute() {
  const route = parseRoute(location.hash);
  if (!HOME.includes(route.view)) delete root.dataset.entering;
  const changedView = current?.view !== route.view;
  if (mobileMenu.open) closeMenu();
  const usesTwin = ['twin', 'data'].includes(route.view);
  const returning = report.open;
  const overlay = placeReport(route, usesTwin);
  for (const section of document.querySelectorAll('.route-view')) {
    const shown = section.dataset.routeView.split(' ').includes(usesTwin ? 'twin' : route.view);
    section.hidden = !shown && !(overlay && section.id === 'arenaView');
  }
  showPlace(route.view);
  if (route.view !== 'studio') studio.close();
  if (route.view !== 'lab') void lab.close();
  if (!usesTwin) twin?.close();
  const home = HOME.includes(route.view), staying = home && HOME.includes(current?.view);
  if (!home && !overlay) arena?.close();
  if (home) insights.openMatches();
  if (route.view === 'findings') insights.open();
  if (route.view === 'studio') {
    void studio.open(route);
    rememberStudio(route);
  }
  if (route.view === 'lab') void lab.open(route);
  if (changedView && current && !staying && !overlay && !(returning && home)) {
    window.scrollTo({top: 0, behavior: 'instant'});
    document.getElementById('main').focus({preventScroll: true});
  }
  current = route;
  if (usesTwin) void openTwin(route);
  if (home) void openArena(route, {instant: !staying});
}

document.getElementById('motionToggle').addEventListener('click', () => {
  const next = isReducedMotion() ? 'full' : 'reduced';
  try { localStorage.setItem('p2p-motion', next); } catch (_) { /* preference is a convenience only */ }
  applyMotion(next);
});
media?.addEventListener?.('change', () => { if (!storedMotion()) applyMotion(null); });
applyMotion(storedMotion());
window.addEventListener('hashchange', handleRoute);
handleRoute();

// Every Research match menu shows both club badges.
attachMatchPickers();
