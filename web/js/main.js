/* Pose2Pitch shell (ux_v2): Insights · Match Studio · Research Lab with hash routing.
   The full-match workspace (app.js) loads lazily inside Research Lab. */
import {parseRoute} from './router.js';
import {createStudio} from './studio.js';
import {createInsights} from './insights.js';
import {createLab} from './lab.js';

const root = document.documentElement;
const TITLES = {insights: 'Insights', studio: 'Match Studio', lab: 'Research Lab'};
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
  button.textContent = reduced ? 'Motion off' : 'Reduce motion';
  studio?.setReducedMotion(reduced);
}

let current = null;
/** Go to a hash route; replace rewrites history (re-routing unless silent) and an unchanged hash re-runs the router. */
function navigate(hash, {replace = false, silent = false} = {}) {
  if (replace) {
    history.replaceState(null, '', hash);
    if (!silent) handleRoute();
  } else if (location.hash === hash) handleRoute();
  else location.hash = hash;
}

const studio = createStudio({isReducedMotion, navigate});
const insights = createInsights({navigate});
const lab = createLab();

/** Render the current hash route: toggle sections and nav, set the title, open or close Studio, Insights and Lab. */
function handleRoute() {
  const route = parseRoute(location.hash);
  const changedView = current?.view !== route.view;
  for (const section of document.querySelectorAll('.route-view')) section.hidden = section.dataset.routeView !== route.view;
  for (const link of document.querySelectorAll('.p2p-nav a')) {
    if (link.dataset.route === route.view) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  }
  document.title = `${TITLES[route.view]} · Pose2Pitch`;
  if (route.view !== 'studio') studio.close();
  if (route.view !== 'lab') lab.close();
  if (route.view === 'insights') insights.open();
  if (route.view === 'studio') {
    void studio.open(route);
    if (route.episodeId) document.querySelector('.p2p-nav a[data-route=studio]').href = `#/studio/${route.matchId}/${encodeURIComponent(route.episodeId)}`;
  }
  if (route.view === 'lab') void lab.open(route);
  if (changedView && current) {
    window.scrollTo({top: 0});
    document.getElementById('main').focus({preventScroll: true});
  }
  current = route;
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
