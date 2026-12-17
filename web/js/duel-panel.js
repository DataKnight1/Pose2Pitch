/* Duels inside the match page: the list of duels, and one duel explained in a coach's words while it plays. */
import {coachStory} from './coach-story.js';
import {teamLogo} from './identity.js';
import {escapeHtml} from './workspace.js';

const VERB = {pressure: 'presses', counter_press: 'counter-presses', recovery_press: 'recovers to press',
  pressing: 'presses', other: 'closes down'};
const FILTERS = {pose: 'With body pose', shot: 'Led to a shot', all: 'All duels'};
const PAGE = 40;

/** Seconds with one decimal, or a dash. */
const seconds = value => Number.isFinite(value) ? `${value.toFixed(2)} s` : '–';

/** A club badge from the optional local assets, with the neutral badge as fallback. */
export const teamBadge = (teamId, name = '') => `<img class="badge" src="${teamLogo(teamId)}" alt=""
  width="20" height="20" loading="lazy" data-fallback="/assets/common/fallback-team.svg" title="${escapeHtml(name)}">`;

/** Short headline in a coach's words, for example "Waddingham presses Cook". */
export function duelTitle(episode) {
  /** Surname, or the short name. */
  const who = person => person?.last_name || person?.short_name || 'a player';
  return `${who(episode.defender)} ${VERB[episode.subtype] || VERB.other} ${who(episode.carrier)}`;
}

/** The defender's state nearest a duel time (match clock of the period), or null. */
export function focalAt(focal, t) {
  if (!focal?.length) return null;
  let best = focal[0];
  for (const row of focal) if (Math.abs(row.t - t) < Math.abs(best.t - t)) best = row;
  return Math.abs(best.t - t) <= 150 ? best : null;
}

/** Bind the Duels tab: `onOpen(episodeId)` opens a duel, `onJump(clock)` moves the replay. */
export function createDuelPanel({host, onOpen, onJump, tacticalHref}) {
  let episodes = [], groups = null, filter = 'pose', shown = PAGE, bundle = null, current = null, meta = null;
  host.innerHTML = `<div class="duel-list" data-list>
      <p class="live-caption">Every defensive duel of the match. Choose one to watch it from behind the defender, with
        what a coach would look at.</p>
      <div class="duel-filter" role="group" aria-label="Show">${Object.entries(FILTERS).map(([key, text]) =>
        `<button type="button" data-filter="${key}" aria-pressed="${key === filter}">${text}</button>`).join('')}</div>
      <ol class="duel-items" data-items></ol>
      <button type="button" class="btn" data-more hidden>Show more duels</button>
    </div>
    <article class="duel-open" data-open hidden>
      <button type="button" class="duel-back" data-back>All duels</button>
      <h3 data-title></h3>
      <p class="duel-situation" data-situation></p>
      <dl class="duel-now" data-duel-now></dl>
      <h4>Cover and body position</h4>
      <p data-body></p>
      <h4>How it ended</h4>
      <p data-ending></p>
      <div class="duel-moments" data-moments></div>
      <div class="duel-actions"><a class="btn" data-tactical>Tactical board</a></div>
      <h4>Similar duels</h4>
      <p class="live-caption" data-group></p>
      <ol class="duel-similar" data-similar></ol>
    </article>`;
  /** First element matching a selector. */
  const el = selector => host.querySelector(selector);

  /** Duels allowed by the filter. */
  function visible() {
    if (filter === 'all') return episodes;
    if (filter === 'shot') return episodes.filter(e => e.outcome?.lead_to_shot);
    return episodes.filter(e => e.pose?.status && e.pose.status !== 'unavailable');
  }
  /** One duel as a list button. */
  const item = e => `<li><button type="button" data-duel="${escapeHtml(e.episode_id)}"
      ${current === e.episode_id ? 'aria-current="true"' : ''}>${teamBadge(e.defender?.team_id, e.defender?.team_short)}
      <span><b>${escapeHtml(duelTitle(e))}</b><small>${escapeHtml(`${e.clock} ${e.period_label}`)}${e.outcome?.lead_to_shot
        ? ', led to a shot' : ''}</small></span></button></li>`;
  /** Redraw the list. */
  function showList() {
    const rows = visible();
    el('[data-items]').innerHTML = rows.slice(0, shown).map(item).join('')
      || '<li class="live-empty">No duel matches this filter.</li>';
    el('[data-more]').hidden = rows.length <= shown;
    for (const button of host.querySelectorAll('[data-filter]')) {
      button.setAttribute('aria-pressed', String(button.dataset.filter === filter));
    }
  }

  /** Explain one duel. */
  function showDuel(next) {
    bundle = next;
    current = next.episode_id;
    el('[data-list]').hidden = true;
    el('[data-open]').hidden = false;
    const d = next.actors.defender, c = next.actors.carrier, anchor = next.summary.anchor;
    el('[data-title]').textContent = duelTitle({defender: d, carrier: c, subtype: next.subtype});
    const story = coachStory(next), pass = next.key_moments?.pass, peak = next.summary.drd_peak;
    el('[data-situation]').textContent = story.play;
    el('[data-body]').textContent = story.turn + ' ' + story.scan;
    el('[data-ending]').textContent = story.result;
    const moments = [['Pass played', pass?.end_t], ['Duel starts', next.key_moments?.anchor],
      ['Pass received', next.key_moments?.reception], ['Largest modelled delay', peak?.t]]
      .filter(([, t]) => Number.isFinite(t));
    el('[data-moments]').innerHTML = moments.map(([text, t]) =>
      `<button type="button" data-moment="${Number(t)}">${escapeHtml(text)}</button>`).join('');
    el('[data-tactical]').href = tacticalHref(next);
    const own = groups?.duels?.[next.episode_id], group = groupOf(next.episode_id);
    el('[data-group]').textContent = group
      ? `${group.label}. ${group.size} duels look like this; ${Math.round(group.regain_share * 100)}% won the ball back.` : '';
    const known = new Map(episodes.map(e => [e.episode_id, e]));
    el('[data-similar]').innerHTML = (own?.neighbours || []).filter(id => known.has(id)).slice(0, 5)
      .map(id => item(known.get(id))).join('') || '<li class="live-empty">No similar duel found.</li>';
    update(anchor.t);
  }
  /** Group of one duel, if the groups loaded. */
  const groupOf = id => groups?.groups?.find(g => g.id === groups.duels?.[id]?.group) || null;

  /** Live readout at a duel time: distance, goal side, body and time to get back. */
  function update(t) {
    if (!bundle) return;
    const row = focalAt(bundle.focal, t);
    const c = bundle.actors.carrier.short_name;
    const gap = Number.isFinite(row?.distance_to_carrier_m) ? `${row.distance_to_carrier_m.toFixed(1)} m` : 'Unknown';
    el('[data-duel-now]').innerHTML = row ? `<dt>Distance to ${escapeHtml(c)}</dt><dd>${gap}</dd>
      <dt>Goal-side</dt><dd>${row.goal_side == null ? 'Unknown' : row.goal_side ? 'Yes' : 'Outside the cover line'}</dd>
      <dt>Body</dt><dd>${Number.isFinite(row.facing_offset_deg) ? `${Math.round(row.facing_offset_deg)}° from his cover line`
        : 'not measured'}</dd>
      <dt>Time to get goal-side</dt><dd>${seconds(row.t_pose_s ?? row.t_xy_s)}${Number.isFinite(row.drd_s) && row.drd_s > .01
        ? ` (+${seconds(row.drd_s)} for the turn)` : ''}</dd>` : '<dt>Now</dt><dd>Outside the duel</dd>';
  }

  host.addEventListener('click', event => {
    const target = event.target;
    const filterButton = target.closest('[data-filter]');
    if (filterButton) { filter = filterButton.dataset.filter; shown = PAGE; showList(); return; }
    if (target.closest('[data-more]')) { shown += PAGE; showList(); return; }
    if (target.closest('[data-back]')) {
      el('[data-open]').hidden = true; el('[data-list]').hidden = false; showList(); return;
    }
    const duel = target.closest('[data-duel]');
    if (duel) { onOpen(duel.dataset.duel); return; }
    const moment = target.closest('[data-moment]');
    if (moment && bundle) onJump(Number(moment.dataset.moment) + bundle.anchor_clock_ms - bundle.anchor_timestamp_ms);
  });

  return {
    /** Use the duels of one match and their groups. */
    setMatch(nextMeta, list, clusters) {
      meta = nextMeta; episodes = list || []; groups = clusters; bundle = null; current = null; shown = PAGE;
      if (!episodes.some(e => e.pose?.status && e.pose.status !== 'unavailable')) filter = 'all';
      el('[data-open]').hidden = true; el('[data-list]').hidden = false;
      showList();
    },
    /** Show one duel's explanation. */
    show: showDuel,
    /** Follow the playhead (match clock of the duel's period). */
    update,
    /** The duel being explained, if any. */
    get bundle() { return bundle; },
  };
}
