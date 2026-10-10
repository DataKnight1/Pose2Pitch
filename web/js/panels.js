// Research Lab sections (spec 32): the full-match workspace, physical demand and native readers.
const views = {
  readers: ['readers'],
  workspace: ['roster', 'pitch', 'selected', 'biomechanics', 'temporal', 'context'],
  metrics: ['performance'],
};
let applyView = null;

/** Switch the legacy dashboard to one Research Lab section ('workspace', 'metrics' or 'readers'). */
export function setDashboardView(view) {
  applyView?.(views[view] ? view : 'workspace');
}

// app.js calls this after registering its renderers and resize listener.
/** Wire Research Lab tabs, view navigation and pitch focus once (guarded by data-panels-ready). */
export function setupPanels() {
  const dashboard = document.getElementById('dashboard');
  if (!dashboard || dashboard.dataset.panelsReady === 'true') return;
  dashboard.dataset.panelsReady = 'true';
  let resizeFrame;
  /** Coalesce redraws: dispatch one window 'resize' event on the next animation frame. */
  const redraw = () => {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
  };
  const tabGroups = [...document.querySelectorAll('[data-tab-group]')];
  /** Activate one tab in a group: update tab state, show its panel, hide the others, then redraw. */
  const selectTab = (group, targetId) => {
    group.querySelectorAll('[data-panel-target]').forEach(button => {
      const active = button.dataset.panelTarget === targetId;
      button.classList.toggle('active', active);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
      document.getElementById(button.dataset.panelTarget).hidden = !active;
    });
    redraw();
  };
  tabGroups.forEach(group => {
    const buttons = [...group.querySelectorAll('[data-panel-target]')];
    buttons.forEach((button, index) => {
      button.addEventListener('click', () => selectTab(group, button.dataset.panelTarget));
      button.addEventListener('keydown', event => {
        let next;
        if (event.key === 'ArrowRight') next = (index + 1) % buttons.length;
        if (event.key === 'ArrowLeft') next = (index - 1 + buttons.length) % buttons.length;
        if (event.key === 'Home') next = 0;
        if (event.key === 'End') next = buttons.length - 1;
        if (next === undefined) return;
        event.preventDefault();
        selectTab(group, buttons[next].dataset.panelTarget);
        buttons[next].focus();
      });
    });
  });
  const navigation = [...document.querySelectorAll('[data-dashboard-view]')];
  const sections = [...dashboard.querySelectorAll('[data-dashboard-section]')];
  const focusButton = document.getElementById('focusPitch');
  /** Turn pitch focus mode on or off and update the focus button's pressed state, label and title. */
  const setFocus = active => {
    dashboard.dataset.pitchFocus = String(active);
    focusButton.setAttribute('aria-pressed', String(active));
    focusButton.setAttribute('aria-label', active ? 'Exit pitch focus' : 'Focus pitch');
    focusButton.title = active ? 'Exit pitch focus' : 'Focus pitch';
    redraw();
  };
  focusButton.addEventListener('click', () => setFocus(dashboard.dataset.pitchFocus !== 'true'));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && dashboard.dataset.pitchFocus === 'true') {
      setFocus(false);
      focusButton.focus();
    }
  });
  window.addEventListener('matchchange', () => setFocus(false));
  /** Show one Research Lab view: exit pitch focus, update nav and section visibility, emit dashboardviewchange. */
  applyView = view => {
    setFocus(false);
    dashboard.dataset.activeView = view;
    navigation.forEach(item => {
      const active = item.dataset.dashboardView === view;
      item.classList.toggle('active', active);
      item.setAttribute('aria-pressed', String(active));
    });
    sections.forEach(section => { section.hidden = !views[view].includes(section.dataset.dashboardSection); });
    window.dispatchEvent(new CustomEvent('dashboardviewchange', {detail: view}));
    redraw();
  };
  navigation.forEach(button => {
    const sectionNames = views[button.dataset.dashboardView] || [];
    button.setAttribute(
      'aria-controls',
      sections.filter(
        section => sectionNames.includes(section.dataset.dashboardSection)
      ).map(section => section.id).join(' ')
    );
    button.addEventListener('click', () => applyView(button.dataset.dashboardView));
  });
  sections.forEach(section => { section.hidden = !views.workspace.includes(section.dataset.dashboardSection); });
  // app.js owns mode changes; mirror its active classes for assistive technology.
  dashboard.querySelectorAll('.segmented, .layer-controls, .pose-buttons').forEach(group => {
    /** Mirror each button's active class into aria-pressed. */
    const sync = () => group.querySelectorAll('button').forEach(
      button => button.setAttribute('aria-pressed', String(button.classList.contains('active')))
    );
    sync();
    group.addEventListener('click', () => queueMicrotask(sync));
  });
}
