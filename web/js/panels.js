const views = {
  readers: ['readers'],
  match: ['roster', 'pitch', 'selected', 'temporal', 'context'],
  tactical: ['roster', 'pitch', 'temporal', 'context'],
  player: ['roster', 'pitch', 'selected', 'temporal', 'performance'],
  pose: ['roster', 'pitch', 'selected', 'biomechanics', 'temporal'],
  metrics: ['pitch', 'selected', 'temporal', 'performance'],
};

// app.js calls this after registering its renderers and resize listener.
export function setupPanels() {
  const dashboard = document.getElementById('dashboard');
  if (!dashboard || dashboard.dataset.panelsReady === 'true') return;
  dashboard.dataset.panelsReady = 'true';
  let resizeFrame;
  const redraw = () => {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
  };
  const tabGroups = [...document.querySelectorAll('[data-tab-group]')];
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
  navigation.forEach(button => {
    const sectionNames = views[button.dataset.dashboardView];
    button.setAttribute('aria-controls', sections.filter(section => sectionNames.includes(section.dataset.dashboardSection)).map(section => section.id).join(' '));
    button.addEventListener('click', () => {
      const view = button.dataset.dashboardView;
      setFocus(false);
      dashboard.dataset.activeView = view;
      navigation.forEach(item => {
        const active = item === button;
        item.classList.toggle('active', active);
        item.setAttribute('aria-pressed', String(active));
      });
      sections.forEach(section => { section.hidden = !views[view].includes(section.dataset.dashboardSection); });
      window.dispatchEvent(new CustomEvent('dashboardviewchange', {detail: view}));
      const selectedGroup = tabGroups.find(group => group.dataset.tabGroup === 'selected');
      if (selectedGroup && ['match', 'player', 'pose', 'metrics'].includes(view)) {
        selectTab(selectedGroup, view === 'metrics' ? 'readinessPane' : view === 'player' ? 'orientationPane' : 'posePane');
      }
      redraw();
    });
  });
  sections.forEach(section => { section.hidden = !views.match.includes(section.dataset.dashboardSection); });
  // app.js owns mode changes; mirror its active classes for assistive technology.
  document.querySelectorAll('.segmented, .layer-controls, .pose-buttons').forEach(group => {
    const sync = () => group.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button.classList.contains('active'))));
    sync();
    group.addEventListener('click', () => queueMicrotask(sync));
  });
}
