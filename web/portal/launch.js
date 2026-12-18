/* Application entry point for the self-contained portal. Only the public viewer may be cached. */
import {openPackage} from './reader.js';
import {arenaHash, twinHash} from '../js/router.js';

/** Look up a control in the standalone portal. */
const byId = id => document.getElementById(id);
const library = byId('library'), status = byId('library-status'), input = byId('packageFile');
const dialog = byId('libraryDialog'), actions = byId('savedActions');
const badgeFiles = byId('badgeFiles'), selectedBadges = new Map();
let opening = false;

/** Match only local images to authoritative team metadata, never infer an identity from a filename. */
const badgeKey = name => name.normalize('NFC').trim().toLowerCase();

/** Keep optional SVGs in this tab. The browser decodes them as images, never as inline markup. */
function selectBadges(files) {
  for (const file of files) {
    if (/\.svg$/i.test(file.name)) selectedBadges.set(badgeKey(file.name.replace(/(?:_Logo)?\.svg$/i, '')), file);
  }
  const count = selectedBadges.size;
  byId('badgeHint').textContent = count + (count === 1 ? ' logo selected' : ' logos selected');
}

/** Use the project's prepared assets only when running the standalone file in its build folder. */
function privateBadges(files) {
  const badges = new Map();
  const local = location.protocol === 'file:' && location.pathname.endsWith('/portal-dist/index.html');
  for (const {kind, meta} of files) {
    if (kind !== 'private') continue;
    for (const side of ['home', 'away']) {
      const id = Number(meta[`${side}_team_id`]);
      if (!Number.isSafeInteger(id) || id <= 0 || badges.has(id)) continue;
      const name = meta[`${side}_team_name`];
      const svg = selectedBadges.get(String(id)) || (name && selectedBadges.get(badgeKey(name)));
      if (svg) badges.set(id, URL.createObjectURL(new Blob([svg], {type:'image/svg+xml'})));
      else if (local) badges.set(id, new URL(`teams/${id}/logo.svg`, new URL('../web/assets/', location.href)).href);
    }
  }
  return badges;
}

/** Read the embedded synthetic example without a data or network request. */
function example() {
  const bytes = atob(byId('samplePackage').textContent);
  return new Blob([Uint8Array.from(bytes, c => c.charCodeAt(0))]);
}

/** One file per match. A request never falls back to another match or an HTTP endpoint. */
function install(files) {
  const byMatch = new Map(files.map(file => [file.id, file]));
  if (byMatch.size !== files.length) throw new Error('Choose only one package per match.');
  const matches = files.flatMap(file => file.matches);
  const demo = files[0].kind === 'demo';
  window.posePackage = {
    byMatch, demo,
    badges: privateBadges(files),
    async request(url, options) {
      if (url === '/api/matches') return matches;
      const match = url.match(/^\/api\/matches\/(\d+)\//);
      const file = match ? byMatch.get(Number(match[1])) : files[0];
      if (!file) throw new Error('Open the package for this match in the library.');
      return file.request(url, options);
    },
  };
  const selector = document.createElement('button');
  selector.id = 'libraryAccess';
  selector.type = 'button';
  selector.textContent = demo ? 'Simulation' : 'Library';
  selector.title = 'Open saved actions or close local files';
  selector.setAttribute('aria-haspopup', 'dialog');
  byId('motionToggle').before(selector);
  selector.onclick = () => dialog.showModal();
  const names = [], moments = [];
  for (const file of files) {
    const {meta, profile, snapshots} = file;
    const label = meta.home_team_name + ' · ' + meta.away_team_name;
    names.push(label + ' — ' + (demo ? 'simulated match' : profile) + ' · ' + snapshots.length + ' saved views');
    const group = document.createElement('optgroup');
    group.label = label;
    for (const [period, t, player, target] of snapshots) {
      const who = meta.players.find(p => p.player_id === player)?.short_name || 'Team';
      const clock = Math.floor(t / 60000) + ':' + ((t % 60000) / 1000).toFixed(1).padStart(4, '0');
      group.append(new Option(period + 'H · ' + clock + ' · ' + who, String(moments.length)));
      moments.push({match: file.id, period, t, player, target});
    }
    actions.append(group);
  }
  byId('packageInfo').textContent = names.join(' / ') +
    (demo ? '. Movement, poses and pass values are simulated. Models & evidence uses separate research results' : '') +
    '. Replay covers the whole file. Detailed models are available at saved moments.';
  /** Jump to an explicit subject, period and time from the package index. */
  function jump(twin) {
    const point = moments[Number(actions.value)];
    if (!point) return;
    dialog.close();
    location.hash = twin ? twinHash('twin', {...point, mode:'space'}) : arenaHash(point);
  }
  byId('jumpSample').onclick = () => jump(false);
  byId('jumpTwin').onclick = () => jump(true);
  byId('jumpSample').disabled = byId('jumpTwin').disabled = !moments.length;
  if (demo) byId('forgetPackage').textContent = 'Return to library';
  byId('forgetPackage').onclick = () => {
    window.speechSynthesis?.cancel();
    history.replaceState(null, '', '#');
    location.reload();
  };
}

/** Hold the library above the pitch until the renderer has a populated first frame. */
function prepareEntry(root) {
  const skip = byId('skipApproach'), main = byId('main'), header = document.querySelector('.p2p-header');
  const top = window.scrollY;
  root.dataset.portalStart = 'loading';
  main.inert = header.inert = true;
  library.scrollTop = top;
  let frame = 0, complete;

  /** Release the page even when loading fails, the route changes or the flight is skipped. */
  function finish() {
    cancelAnimationFrame(frame);
    window.removeEventListener('hashchange', finish);
    delete root.dataset.portalStart;
    delete window.posePackage.entry;
    library.hidden = skip.hidden = true;
    main.inert = header.inert = false;
    skip.onclick = null;
    main.focus({preventScroll: true});
    complete?.();
  }

  /** Use the first painted frame as the time origin, independent of file and shader loading. */
  function reveal(draw) {
    if (!draw) {
      finish();
      return;
    }
    return new Promise((resolve, reject) => {
      complete = resolve;
      skip.onclick = finish;
      let last, elapsed = 0;
      /** Keep the cover fading out while the stadium camera begins its approach. */
      function advance(now) {
        if (last == null) {
          last = now;
          root.dataset.portalStart = 'flight';
          library.inert = true;
          skip.hidden = false;
          skip.focus({preventScroll: true});
        }
        // A slow first GPU frame must not consume the whole approach.
        const delta = Math.max(0, now - last);
        last = now;
        elapsed += Math.min(90, delta);
        if (elapsed >= 1750) return finish();
        try {
          draw(elapsed / 1750, delta);
        } catch (error) {
          reject(error);
          return finish();
        }
        if (!library.hidden) frame = requestAnimationFrame(advance);
      }
      frame = requestAnimationFrame(advance);
    });
  }

  window.addEventListener('hashchange', finish, {once: true});
  return {finish, reveal};
}

/** Validate every file before handing control to the existing match router. */
async function start(files, demo = false, models = false) {
  if (opening || !files.length) return;
  opening = true;
  library.setAttribute('aria-busy', 'true');
  for (const button of library.querySelectorAll('button')) button.disabled = true;
  status.textContent = models ? 'Opening models…' : demo ? 'Preparing the stadium…' : 'Checking match packages…';
  try {
    const opened = await Promise.all(files.map(file => openPackage(file, demo ? 'demo' : 'private')));
    install(opened);
    const root = document.documentElement;
    if (models || location.hash.startsWith('#/findings')) history.replaceState(null, '', '#/lab/models');
    else if (!location.hash || location.hash === '#/insights') history.replaceState(null, '', '#/arena');
    if (location.hash.startsWith('#/arena')) {
      window.posePackage.entry = prepareEntry(root);
    } else library.hidden = true;
    delete root.dataset.library;
    window.scrollTo(0, 0);
    await import('../js/main.js');
    if (models) byId('main').focus();
  } catch (error) {
    window.posePackage?.entry?.finish();
    library.removeAttribute('aria-busy');
    for (const button of library.querySelectorAll('button')) button.disabled = false;
    library.inert = false;
    library.hidden = false;
    document.documentElement.dataset.library = '';
    delete document.documentElement.dataset.entering;
    status.textContent = error instanceof SyntaxError ? 'Unreadable package. Choose a valid .p2p file.' : error.message;
    opening = false;
  }
}

byId('chooseBadges').onclick = () => badgeFiles.click();
badgeFiles.onchange = () => { selectBadges(badgeFiles.files); badgeFiles.value = ''; };
byId('choosePackage').onclick = () => input.click();
input.onchange = () => { void start([...input.files]); input.value = ''; };
byId('playDemo').onclick = () => void start([example()], true);
byId('portalModels').onclick = () => void start([example()], true, true);
library.ondragover = event => { event.preventDefault(); library.dataset.drop = ''; };
library.ondragleave = () => { delete library.dataset.drop; };
library.ondrop = event => {
  event.preventDefault();
  delete library.dataset.drop;
  const files = [...event.dataTransfer.files];
  const images = files.filter(file => /\.svg$/i.test(file.name));
  if (images.length) selectBadges(images);
  void start(files.filter(file => !images.includes(file)));
};

if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  navigator.serviceWorker.register('./sw.js').then(() => navigator.serviceWorker.ready).then(() => {
    byId('offlineStatus').textContent = 'Available offline';
  }).catch(() => { byId('offlineStatus').textContent = 'Offline cache unavailable'; });
}
