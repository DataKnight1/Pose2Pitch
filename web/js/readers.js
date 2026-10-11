const tools = {
  tracking: {file: 'SkillCorner_Tracking_Viewer.html', sources: ['metadata', 'tracking']},
  events: {file: 'Dynamic_Events_Explorer.html', sources: ['events']},
};

/** Add reader CSS to a reader window; for the events reader, keep tagging its layout divs as the DOM changes. */
function adaptLayout(win, key) {
  const document = win.document;
  const css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = '/css/readers.css';
  document.head.append(css);
  if (key !== 'events') return;
  /** Add dt-events-* classes to the events reader's filter and legend columns, found by their fixed inline widths. */
  const mark = () => {
    for (const node of document.querySelectorAll('div[style]')) {
      if (node.style.width === '186px' && node.style.flexShrink === '0') {
        node.classList.add('dt-events-filters');
        node.parentElement.classList.add('dt-events-body');
        node.nextElementSibling?.classList.add('dt-events-content');
      }
      if (node.style.width === '212px' && node.style.flexShrink === '0') {
        node.classList.add('dt-events-legend');
        node.parentElement.classList.add('dt-events-plot-row');
        node.previousElementSibling?.classList.add('dt-events-plot');
      }
    }
  };
  let frame;
  const observer = new win.MutationObserver(() => {
    win.cancelAnimationFrame(frame);
    frame = win.requestAnimationFrame(mark);
  });
  observer.observe(document.body, {childList: true, subtree: true});
  win.addEventListener('pagehide', () => observer.disconnect(), {once: true});
  mark();
}

/** Poll check() every 100 ms until true; throw if aborted or after timeout ms. */
async function waitUntil(check, signal, timeout = 90000) {
  const deadline = performance.now() + timeout;
  while (performance.now() < deadline) {
    signal.throwIfAborted();
    if (check()) return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw new Error('Reader did not finish loading. Retry to load the match again.');
}

/** Wire the native SkillCorner readers: tabs, reload, and loading the current match while the readers view is open. */
export function setupReaders(getMatchId) {
  let kind = 'tracking', active = false;
  const entries = new Map();
  const status = document.getElementById('readerStatus');
  /** Iframe element of the given reader. */
  const frameFor = key => document.getElementById(`${key}ReaderFrame`);
  /** Show an entry's status text and state only if it is still the active reader's current entry. */
  const showStatus = (key, entry) => {
    if (key === kind && entries.get(key) === entry) {
      status.textContent = entry.status;
      status.dataset.state = entry.state;
    }
  };
  /** Show the active reader and load the match's local source files into it (reused per match unless reload). */
  async function open(reload = false) {
    const matchId = getMatchId(), key = kind;
    if (!active || !matchId) return;
    for (const name of Object.keys(tools)) {
      frameFor(name).hidden = name !== key;
      const win = frameFor(name).contentWindow;
      if (name !== key && win?.__viewer?.state.playing) win.document.getElementById('playBtn')?.click();
    }
    const previous = entries.get(key);
    if (!reload && previous?.matchId === matchId) { showStatus(key, previous); return; }
    previous?.abort.abort();
    const entry = {matchId, abort: new AbortController(), state: 'loading', status: `Loading ${key} for match ${matchId}...`};
    entries.set(key, entry);
    showStatus(key, entry);
    const {signal} = entry.abort, frame = frameFor(key);
    try {
      const response = await fetch(`/api/matches/${matchId}/reader-files`, {signal});
      if (!response.ok) throw new Error(`Reader sources unavailable (${response.status})`);
      const manifest = await response.json();
      signal.throwIfAborted();
      const url = new URL(`/readers/${tools[key].file}?match=${matchId}&load=${Date.now()}`, location.href).href;
      frame.src = url;
      await waitUntil(() => frame.contentWindow?.location.href === url &&
        (key === 'tracking' ? frame.contentWindow.__viewer : frame.contentDocument?.querySelector('input[type=file]')), signal);
      const win = frame.contentWindow, files = [];
      adaptLayout(win, key);
      for (const name of tools[key].sources) {
        const source = manifest.files.find(item => item.kind === name);
        if (!source?.available) throw new Error(`Missing local ${name} source for match ${matchId}`);
        entry.status = `Reading ${source.name} (${(source.bytes / 1048576).toFixed(1)} MB)...`;
        showStatus(key, entry);
        const download = await fetch(source.url, {signal});
        if (!download.ok) throw new Error(`Unable to read ${source.name} (${download.status})`);
        files.push(new win.File([await download.blob()], source.name, {type: download.headers.get('content-type') || ''}));
      }
      signal.throwIfAborted();
      entry.status = `Parsing ${key} for match ${matchId}...`;
      showStatus(key, entry);
      if (key === 'tracking') {
        await win.__viewer.ingestFilesForSlots(files);
        signal.throwIfAborted();
        win.__viewer.continueToViewer();
        await waitUntil(() => win.__viewer?.state.validIdx?.length > 0 &&
          win.document.getElementById('mainArea')?.style.display === 'flex', signal);
        entry.status = `Match ${matchId} / ${win.__viewer.state.validIdx.length.toLocaleString()} tracking frames`;
      } else {
        const transfer = new win.DataTransfer();
        transfer.items.add(files[0]);
        // The explorer's template renders this input before its app has compiled and bound the change handler. A
        // reload served from the browser cache gets here first and the event is lost, so it is re-sent about once
        // a second until the explorer has read the file (re-reading the same file is harmless).
        let polls = 0;
        await waitUntil(() => {
          const input = win.document.querySelector('input[type=file]');  // gone once the explorer accepts the file
          if (input && !win.__currentCSV && polls++ % 10 === 0) {
            input.files = transfer.files;
            input.dispatchEvent(new win.Event('change', {bubbles: true}));
          }
          return Boolean(win.__currentCSV) && Boolean(win.document.querySelector('svg'));
        }, signal);
        entry.status = `Match ${matchId} / Dynamic events loaded`;
      }
      entry.state = 'ready';
      frame.dataset.loadedMatch = String(matchId);
      showStatus(key, entry);
    } catch (error) {
      if (signal.aborted) return;
      entry.state = 'error';
      entry.status = error.message;
      showStatus(key, entry);
    }
  }
  document.querySelectorAll('[data-reader]').forEach(button => button.addEventListener('click', () => {
    kind = button.dataset.reader;
    document.querySelectorAll('[data-reader]').forEach(item => {
      const selected = item === button;
      item.classList.toggle('active', selected);
      item.setAttribute('aria-pressed', String(selected));
    });
    void open();
  }));
  document.getElementById('readerReload').addEventListener('click', () => { void open(true); });
  window.addEventListener('dashboardviewchange', event => {
    active = event.detail === 'readers';
    for (const key of Object.keys(tools)) {
      const win = frameFor(key).contentWindow;
      if (win?.__viewer?.state.playing) win.document.getElementById('playBtn')?.click();
    }
    if (active) void open();
  });
  window.addEventListener('matchchange', () => {
    for (const entry of entries.values()) entry.abort.abort();
    entries.clear();
    for (const key of Object.keys(tools)) {
      frameFor(key).src = 'about:blank';
      delete frameFor(key).dataset.loadedMatch;
    }
    if (active) void open();
  });
}
