/* Full-match review. Filtering the roster never changes either team's totals. */
import {api, getJSON} from './api.js';
import {drawBody} from './arena-analysis.js';
import {playerName, teamLogo} from './identity.js';
import {escapeHtml} from './workspace.js';
import {clockLabel} from './studio.js';

const fields = [
  ['distance_m', 'Total distance', 'm'],
  ['hsr', 'High-speed running', 'm'],
  ['sprint_distance_m', 'Sprint distance', 'm'],
  ['demand_accel_count', 'Accelerations', 'samples'],
  ['demand_decel_count', 'Decelerations', 'samples'],
  ['sprint_count', 'Sprint starts', ''],
];
const finite = Number.isFinite;
const count = new Intl.NumberFormat('en', {maximumFractionDigits: 1});
/** Preserve nulls, including sample counts on unused substitutes. */
function physical(row, field) {
  if (!finite(row.distance_m)) return null;
  if (field !== 'hsr') return row[field];
  return finite(row.high_intensity_distance_m) && finite(row.sprint_distance_m)
    ? Math.max(0, row.high_intensity_distance_m - row.sprint_distance_m) : null;
}
/** Distinguish zero activity from an unavailable measure. */
const fmt = n => finite(n) ? count.format(n) : '—';
/** Badge and team name from this match only. */
const teamLabel = team => `<img class="badge" alt="" width="30" height="30"
  src="${teamLogo(team.team_id)}" data-fallback="/assets/common/fallback-team.svg">
  ${escapeHtml(team.name || team.side)}`;

/** Compare totals on the same scale within each row. */
function comparison(teams, players) {
  const squads = teams.map(team => players.filter(p => p.team_id === team.team_id));
  const rows = fields.map(([field, label, unit]) => {
    const totals = squads.map(squad => {
      const values = squad.map(p => physical(p, field)).filter(finite);
      return values.length ? values.reduce((sum, n) => sum + n, 0) : null;
    });
    const max = Math.max(...totals, 1);
    /** Each track reaches the larger of the two totals. */
    const bar = n => `<i><u style="width:${finite(n) ? 100 * n / max : 0}%"></u></i>`;
    return `<div class="compare-line"><b>${fmt(totals[0])}</b>${bar(totals[0])}
      <span>${label} <small>${unit ? '(' + unit + ')' : ''}</small></span>${bar(totals[1])}<b>${fmt(totals[1])}</b></div>`;
  });
  return `<div class="compare-teams">${teams.map(t => `<strong>${teamLabel(t)}</strong>`).join('')}</div>
    ${rows.join('')}`;
}

/** Show a measured example for each nonempty modal bin. */
function postureCard(label, band, key) {
  const e = band.example;
  const coverage = `${fmt(band.usable)} of ${fmt(band.steps)} steps with usable pose`;
  if (!e) return `<article><h4>${label}</h4><p>${band.steps ? 'Pose unavailable' : 'No qualifying steps'}</p>
    <small>${coverage}</small></article>`;
  /** Lower bound included, upper excluded. */
  const range = a => `${a}–${a + 10}°`;
  return `<article><h4>${label}</h4><div class="posture-example">
    ${e.skeleton ? '<canvas width="240" height="312" aria-label="Running pose"></canvas>' : ''}
    <div><strong>${range(e.lean_bin_deg)}</strong> trunk lean<br>
    <strong>${range(e.bend_bin_deg)}</strong> knee bend
    <p>${fmt(band.count)} samples · ${fmt(100 * band.count / band.usable)}% of usable</p></div></div>
    <small>${coverage}. Example confidence ${fmt(e.pose_confidence)}%.</small>
    <button class="btn btn-ghost" data-run="${key}">View on pitch · ${e.period}H ${clockLabel(e.timestamp_ms)}</button>
    </article>`;
}

/** Own request lifetimes independently of playback, including rapid player switches. */
export function createDemands(onPitch) {
  const dialog = document.getElementById('demands'), host = document.getElementById('demandData');
  /** Look up controls only within the current report. */
  const find = selector => host.querySelector(selector);
  let generation = 0, pending;
  dialog.addEventListener('close', () => { generation++; pending?.abort(); });
  dialog.addEventListener('error', event => {
    const image = event.target;
    if (image instanceof HTMLImageElement && image.dataset.fallback) {
      image.src = image.dataset.fallback;
      delete image.dataset.fallback;
    }
  }, true);

  /** Bind the player profile and keep table keyboard focus through a selection. */
  async function profile(match, player) {
    pending?.abort();
    pending = new AbortController();
    const {signal} = pending;
    const box = find('.run-profile');
    const id = player.player_id;
    for (const button of host.querySelectorAll('[data-athlete]')) {
      button.setAttribute('aria-pressed', String(Number(button.dataset.athlete) === id));
    }
    box.innerHTML = `<div class="run-heading"><small>${escapeHtml(player.team_name || '')} · ${fmt(player.minutes_played)} min tracked</small>
      <h3>${escapeHtml(playerName(player))}</h3>
      <p>${fmt(player.distance_m)} m total · ${fmt(finite(player.max_speed_mps) ? player.max_speed_mps * 3.6 : null)} km/h peak</p>
      <button class="btn btn-primary" type="button">Follow on pitch</button></div>
      <h3>Most common posture</h3><div class="run-bands" role="status">Reading poses…</div>`;
    /** Return to this player on the frozen sample or at the selected running step. */
    const go = example => { dialog.close(); onPitch(id, example); };
    find('.run-heading button').onclick = () => go(null);
    const bands = find('.run-bands');
    try {
      const data = await getJSON(`/api/matches/${match}/players/${id}/running-posture`, {signal});
      if (signal.aborted) return;
      if (data.player_id !== id || data.match_id !== match) throw new Error('Sample mismatch');
      bands.innerHTML = postureCard('High-speed running', data.bands.hsr, 'hsr')
        + postureCard('Sprinting', data.bands.sprint, 'sprint')
        + `<small>${escapeHtml(data.metric_version)} · Paired 10° bands, mean bend of both knees.
          Measured within 20 ms, confidence ≥50%. Ties use the earliest example.</small>`;
      for (const button of bands.querySelectorAll('[data-run]')) {
        const e = data.bands[button.dataset.run].example;
        const canvas = button.closest('article').querySelector('canvas');
        if (canvas) drawBody(canvas, e.skeleton, 28, '#ffd23f');
        button.onclick = () => go(e);
      }
    } catch (error) {
      if (!signal.aborted) bands.textContent = `Running poses unavailable. ${error.message}`;
    }
  }

  /** Render a searchable, sortable table alongside the player profile. */
  function render(match, meta, selected, review) {
    const teams = [...meta.teams].sort((a, b) => Number(b.side === 'home') - Number(a.side === 'home'));
    const players = review.players.map(p => ({...meta.players.find(m => m.player_id === p.player_id), ...p}));
    const limits = review.thresholds;
    host.innerHTML = `<section class="team-comparison">${comparison(teams, players)}</section>
      <p class="demand-note">Derived from valid tracking steps, including extrapolated positions.
      High speed ${limits.high_intensity_mps} to &lt;${limits.sprint_mps} m/s · Sprint ≥${limits.sprint_mps} m/s.
      Acceleration &gt; +${limits.demand_mps2} and deceleration &lt; −${limits.demand_mps2} m/s² count samples, including consecutive ones.
      A dash means unavailable.</p>
      <div class="demand-layout"><div class="demand-roster">
        <div class="run-filter"><input type="search" placeholder="Find a player" aria-label="Find a player">
        <select aria-label="Filter by team"><option value="">Both teams</option>
        ${teams.map(t => `<option value="${t.team_id}">${escapeHtml(t.name)}</option>`).join('')}</select>
        <span aria-live="polite"></span></div>
        <div class="run-scroll" tabindex="0"><table aria-label="Physical demands by player"><thead><tr>
        ${[['name','Player',''],...fields].map(([key,label,unit]) => `<th scope="col">
          <button type="button" data-sort="${key}">${label} <small>${unit}</small></button></th>`).join('')}
        </tr></thead><tbody></tbody></table></div></div>
        <aside class="run-profile" aria-label="Player physical profile"></aside></div>`;
    let field = 'distance_m', direction = -1, active = selected;
    const search = find('input'), filter = find('select'), body = find('tbody');
    /** Sort only available measures, with missing entries always last. */
    function refresh() {
      const query = search.value.toLowerCase().trim();
      const rows = players.filter(p => (!filter.value || String(p.team_id) === filter.value)
        && playerName(p).toLowerCase().includes(query)).sort((a, b) => {
        if (field === 'name') return direction * playerName(a).localeCompare(playerName(b));
        const x = physical(a, field), y = physical(b, field);
        return finite(x) && finite(y) ? direction * (x - y) : Number(finite(y)) - Number(finite(x));
      });
      find('.run-filter span').textContent = `${rows.length} players`;
      for (const b of host.querySelectorAll('[data-sort]')) {
        b.parentElement.setAttribute('aria-sort', b.dataset.sort !== field ? 'none'
          : direction === 1 ? 'ascending' : 'descending');
      }
      body.innerHTML = rows.map(p => `<tr><th scope="row">
        <button data-athlete="${p.player_id}" aria-pressed="${active === p.player_id}">
        ${escapeHtml(playerName(p))}<small>${escapeHtml(p.team_name || '')}</small></button></th>
        ${fields.map(([key]) => `<td>${fmt(physical(p, key))}</td>`).join('')}</tr>`).join('')
        || '<tr><td colspan="7">No matching players.</td></tr>';
      if (!rows.length) {
        pending?.abort();
        active = null;
        find('.run-profile').textContent = 'Change the filters to select a player.';
      } else if (!rows.some(p => p.player_id === active) || !find('.run-heading')) {
        const first = rows.find(p => p.player_id === active) || rows[0];
        active = first.player_id;
        void profile(match, first);
      }
    }
    for (const button of host.querySelectorAll('[data-sort]')) button.onclick = () => {
      const next = button.dataset.sort;
      direction = field === next ? -direction : next === 'name' ? 1 : -1;
      field = next;
      refresh();
    };
    search.oninput = filter.onchange = refresh;
    body.onclick = event => {
      const button = event.target.closest('tr')?.querySelector('[data-athlete]');
      if (!button) return;
      active = Number(button.dataset.athlete);
      void profile(match, players.find(p => p.player_id === active));
      if (innerWidth <= 960) find('.run-profile').scrollIntoView({block: 'start'});
    };
    refresh();
  }

  /** Open immediately and ignore results after closing or changing matches. */
  async function open(match, meta, selected) {
    const current = ++generation;
    host.textContent = 'Loading team and player totals…';
    dialog.showModal();
    dialog.scrollTop = 0;
    try {
      const review = await api.performanceReview(match);
      if (current === generation && dialog.open) render(match, meta, selected, review);
    } catch (error) {
      if (current === generation) host.textContent = `Physical demands unavailable. ${error.message}`;
    }
  }
  return {open};
}
