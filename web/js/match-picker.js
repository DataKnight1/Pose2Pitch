/* A match menu with both club badges, laid over a native <select> that keeps working for the page's own code. */
import {api} from './api.js';
import {teamLogo} from './identity.js';
import {escapeHtml} from './workspace.js';

let matches = null;

/** A club badge from the optional local assets, with the neutral badge as fallback. */
const badge = (teamId, name) => `<img class="badge" src="${teamLogo(teamId)}" alt=""
  width="24" height="24" loading="lazy" data-fallback="/assets/common/fallback-team.svg" title="${escapeHtml(name)}">`;

/** Both badges, both names and the score of one match. */
const line = m => `${badge(m.home_team_id, m.home_team_name)}<span>${escapeHtml(m.home_team_name)}</span>
  <b>${m.home_score == null ? 'v' : `${Number(m.home_score)}–${Number(m.away_score)}`}</b>
  <span>${escapeHtml(m.away_team_name)}</span>${badge(m.away_team_id, m.away_team_name)}`;

/** Replace a missing badge with the neutral one. Error events do not bubble, so this listens while capturing. */
function fallback(event) {
  const image = event.target;
  const spare = image instanceof HTMLImageElement ? image.dataset.fallback : null;
  if (spare && image.src !== location.origin + spare) image.src = spare;
}

/**
 * Lay a badge menu over a native match <select>. The select stays in the page, hidden, and still receives the
 * value and a `change` event, so the code that fills and reads it does not change.
 */
export function attachMatchPicker(select) {
  if (!select || select.dataset.picker) return;
  select.dataset.picker = 'on';
  const id = `${select.id}Picker`;
  const wrap = document.createElement('div');
  wrap.className = 'match-pick research-pick';
  wrap.innerHTML = `<button type="button" class="match-pick-button" popovertarget="${id}" aria-haspopup="true">Choose a match</button>
    <div id="${id}" class="match-pick-menu" popover aria-label="Choose a match"></div>`;
  select.after(wrap);
  select.classList.add('visually-hidden');
  select.tabIndex = -1;
  select.setAttribute('aria-hidden', 'true');
  const button = wrap.querySelector('button'), menu = wrap.querySelector('[popover]');
  wrap.addEventListener('error', fallback, true);

  /** Show the chosen match on the button and mark it in the menu. */
  async function refresh() {
    matches ??= api.matches().catch(() => []);
    const list = await matches;
    const known = [...select.options].map(option => Number(option.value)).filter(Number.isFinite);
    const shown = list.filter(m => known.includes(m.match_id));
    const current = shown.find(m => String(m.match_id) === select.value);
    button.innerHTML = current ? line(current) : escapeHtml(select.selectedOptions[0]?.textContent || 'Choose a match');
    button.setAttribute('aria-label', current
      ? `Match: ${current.home_team_name} against ${current.away_team_name}. Choose another match` : 'Choose a match');
    menu.innerHTML = shown.map(m => `<button type="button" data-match="${Number(m.match_id)}"
      ${m === current ? 'aria-current="true"' : ''}>${line(m)}</button>`).join('');
  }

  menu.addEventListener('click', event => {
    const choice = event.target.closest('[data-match]');
    if (!choice) return;
    menu.hidePopover();
    if (select.value !== choice.dataset.match) {
      select.value = choice.dataset.match;
      select.dispatchEvent(new Event('change', {bubbles: true}));
    }
    void refresh();
  });
  menu.addEventListener('toggle', event => {
    if (event.newState !== 'open') return;
    const box = button.getBoundingClientRect();
    menu.style.left = `${Math.max(12, Math.min(box.left, innerWidth - menu.offsetWidth - 12))}px`;
    menu.style.top = `${box.bottom + 6}px`;
    menu.querySelector('[aria-current]')?.focus();
  });
  select.addEventListener('change', () => void refresh());
  // The page fills the options and sets the value in one task; the observer runs after both.
  new MutationObserver(() => void refresh()).observe(select, {childList: true, subtree: true});
  // Page code may also set the value without an event; a cheap check keeps the button honest.
  let last = select.value;
  setInterval(() => { if (select.value !== last) { last = select.value; void refresh(); } }, 400);
  void refresh();
}

/** Attach the badge menu to every Research match menu that exists. */
export function attachMatchPickers(ids = ['twinMatch', 'dataMatch', 'matchSelect', 'pickerMatch']) {
  for (const id of ids) attachMatchPicker(document.getElementById(id));
}
