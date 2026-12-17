/* Research Lab: full-match workspace, tracking, events, physical demand and model provenance.
   The legacy workspace (app.js, Three.js) is imported only when one of its sections opens. */
import {api, getJSON} from './api.js';
import {escapeHtml} from './workspace.js';
import {labHash, studioHash, twinHash} from './router.js';
import {createMatchData} from './match-data.js';
import {modelCardsHtml} from './model-cards.js';
import {mountTwinResearch} from './twin-research.js';

const LEGACY_VIEW = {replay: 'workspace', demand: 'metrics'};
const SECTION_COPY = {
  replay: ['Replay and pose', 'Select a player to inspect tracking and measured pose through the match.'],
  demand: ['Physical demand', 'Review tracking-derived movement summaries by team and player.'],
  tracking: ['Tracking data', 'Inspect player and ball positions at a recorded tracking sample.'],
  events: ['Match events', 'Filter Dynamic Events and open their source fields or the corresponding tracking frame.'],
  models: ['Models and evidence', 'How far each model is checked, the experiments behind it, versions and lineage.'],
};
/** Element with the given id. */
const $ = id => document.getElementById(id);

/** "playback clock mm:ss" text for a playback-clock ms value; "" when null. */
function clockText(clockMs) {
  if (clockMs == null) return '';
  const s = Math.max(0, Math.floor(clockMs / 1000));
  return `playback clock ${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

/** Research Lab controller {open, close}; lazily imports the legacy workspace and renders Models & provenance. */
export function createLab() {
  let workspace = null, models = null;
  let revision = 0;
  const matchData = createMatchData();

  /** Fetch provenance and match reports; render experiments, eligibility funnels, versions, lineage and limitations. */
  async function renderModels() {
    const box = $('labModelsContent');
    box.className = 'state-block';
    box.textContent = 'Loading provenance…';
    try {
      const [prov, matches, study, register] = await Promise.all([
        api.provenance(), api.matches().catch(() => []), getJSON('/api/defensive-twin/research').catch(() => null),
        api.models().catch(() => null),
      ]);
      /** Status chip HTML: completed, superseded, smoke run (not evidence), or the recorded/pre-registered status. */
      const statusChip = e => e.status === 'completed' && !e.superseded && !e.not_evidence ? '<span class="chip chip-validated">completed</span>'
        : e.superseded ? '<span class="chip chip-status">superseded</span>'
          : e.not_evidence ? '<span class="chip chip-blocked">smoke run · not evidence</span>'
            : `<span class="chip chip-blocked">${escapeHtml(e.status || 'pre-registered')}</span>`;
      box.className = '';
      box.innerHTML = `
        <nav class="study-nav" aria-label="Evidence dashboard">
          <button type="button" data-study-page="results" aria-pressed="true">Results</button>
          <button type="button" data-study-page="models" aria-pressed="false">Pitch models</button>
          <button type="button" data-study-page="records" aria-pressed="false">Experiment records</button>
        </nav>
        <section aria-labelledby="lab-cards"><h2 id="lab-cards">Models on the match page</h2>
          <p class="chart-caption">What each model shows and how far it has been checked against these two matches.</p>
          <div class="model-cards">${modelCardsHtml(register?.models)}</div></section>
        <section id="labTwinResearch" aria-label="Defensive Twin movement study"></section>
        <section aria-labelledby="lab-exp"><h2 id="lab-exp">Experiments</h2>
          <p class="chart-caption">Pre-registered hypotheses are committed before results; blocked runs refuse partial pose data.</p>
          <div class="data-table-wrap"><table class="data-table"><thead><tr><th>Experiment</th><th>Status</th><th>Commit</th><th>Record</th></tr></thead><tbody>
          ${prov.experiments.map(e => `<tr><td><code>${escapeHtml(e.experiment_id)}</code></td><td>${statusChip(e)}</td><td><code>${escapeHtml((e.git_commit || '—').slice(0, 7))}</code>${e.dirty_worktree ? ' (dirty)' : ''}</td><td>${escapeHtml(e.path)}</td></tr>`).join('')}
          </tbody></table></div></section>
        <section aria-labelledby="lab-funnel"><h2 id="lab-funnel">Case-study eligibility (case_rule_v1)</h2>
          <p class="chart-caption">Every engagement anchor and the first gate it fails. The rule was declared before looking at the data and is never relaxed.</p><div id="reportFunnel">Loading reports…</div></section>
        <section aria-labelledby="lab-versions"><h2 id="lab-versions">Metric and model versions</h2>
          <div class="data-table-wrap"><table class="data-table"><thead><tr><th>Component</th><th>Version</th></tr></thead><tbody>
          ${Object.entries(prov.versions).map(([k, v]) => `<tr><td>${escapeHtml(k.replace(/_/g, ' '))}</td><td><code>${escapeHtml(v)}</code></td></tr>`).join('')}
          <tr><td>episodes (Match Studio)</td><td><code>episode_v1</code></td></tr><tr><td>insights</td><td><code>insights_v1 / insight_rule_v2</code></td></tr>
          </tbody></table></div>
          <p class="chart-caption">Upstream SkillCorner revision <code>${escapeHtml(String(prov.upstream_revision || '—').slice(0, 12))}</code> · pose status ${Object.entries(prov.pose_status || {}).map(([m, s]) => `${escapeHtml(m)}: <b>${escapeHtml(s)}</b>`).join(' · ')}</p></section>
        <section aria-labelledby="lab-derived"><h2 id="lab-derived">Derived tables (lineage catalog)</h2>
          <div class="data-table-wrap"><table class="data-table"><thead><tr><th>Table</th><th>Match</th><th>Version</th><th>Rows</th><th>Input fingerprint</th><th>Code</th></tr></thead><tbody>
          ${(prov.derived_tables || []).map(d => `<tr><td><code>${escapeHtml(d.table_name)}</code></td><td>${d.match_id}</td><td><code>${escapeHtml(d.metric_version)}</code></td><td class="num">${Number(d.row_count).toLocaleString()}</td><td><code>${escapeHtml(String(d.input_fingerprint).slice(0, 12))}</code></td><td><code>${escapeHtml(String(d.code_commit || '').slice(0, 7))}</code>${d.code_dirty ? ' (dirty)' : ''}</td></tr>`).join('') || '<tr><td colspan="6">No derived tables materialized.</td></tr>'}
          </tbody></table></div></section>
        <section aria-labelledby="lab-limits"><h2 id="lab-limits">Limitations and what is not claimed</h2>
          <div id="reportLimits">Loading limitations…</div></section>`;
      mountTwinResearch($('labTwinResearch'), study);
      for (const option of box.querySelectorAll('[data-study-match] option')) {
        option.dataset.matchId = option.text;
        const fixture = matches.find(m => String(m.match_id) === option.text);
        if (fixture) option.text = `${fixture.home_team_name} · ${fixture.away_team_name}`;
      }
      void fillReports(matches).catch(() => {
        $('reportFunnel').textContent = 'Reports unavailable.';
        $('reportLimits').textContent = 'Limitations unavailable.';
      });
      /** Keep result filters intact when inspecting model definitions and their records. */
      function choosePage(name) {
        for (const section of box.querySelectorAll(':scope > section')) {
          const key = section.id === 'labTwinResearch' ? 'results'
            : section.getAttribute('aria-labelledby') === 'lab-cards' ? 'models' : 'records';
          section.hidden = key !== name;
        }
        for (const button of box.querySelectorAll('[data-study-page]')) {
          button.setAttribute('aria-pressed', String(button.dataset.studyPage === name));
        }
      }
      for (const button of box.querySelectorAll('[data-study-page]')) {
        button.onclick = () => choosePage(button.dataset.studyPage);
      }
      const hasResults = study?.metrics?.folds?.length || study?.folds?.length;
      choosePage(hasResults ? 'results' : register?.models?.length ? 'models' : 'records');
      for (const id of ['lab-versions', 'lab-derived']) {
        const section = document.getElementById(id).closest('section');
        const disclosure = document.createElement('details');
        disclosure.className = 'disclosure lab-advanced';
        const summary = document.createElement('summary');
        summary.textContent = document.getElementById(id).textContent;
        const contents = document.createElement('div');
        contents.append(...section.children);
        disclosure.append(summary, contents);
        section.append(disclosure);
      }
    } catch (error) {
      models = null;
      box.className = 'state-block error';
      box.innerHTML = `Provenance could not be loaded: ${escapeHtml(error.message)} <br/><button class="btn" type="button" id="labRetry">Retry</button>`;
      $('labRetry').addEventListener('click', () => { models = renderModels(); });
    }
  }

  /** Allow interactive model results to open while the slower eligibility reports arrive. */
  async function fillReports(matches) {
    const reports = await Promise.all(
      matches.map(m => api.report(m.match_id).catch(error => ({error: error.message, match: {match_id: m.match_id}})))
    );
    const funnel = reports.map(r => {
      const cs = r.case_studies;
      if (!cs) return `<p class="chart-caption">Match ${r.match?.match_id}: report unavailable (${escapeHtml(r.error || 'unknown')}).</p>`;
      if (cs.status === 'unavailable') return `<p class="chart-caption">Match ${r.match.match_id}: ${escapeHtml(cs.reason)}.</p>`;
      const total = cs.n_candidates || 1;
      return `<div><p class="eyebrow" style="margin:8px 0">Match ${r.match.match_id} · ${cs.n_candidates} anchors · ${cs.n_eligible} eligible</p><div class="funnel">${Object.entries(cs.funnel).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
        `<div class="funnel-row ${k === 'eligible' ? 'eligible' : ''}"><span>${escapeHtml(k.replace(/_/g, ' '))}</span><span class="funnel-bar"><i style="width:${(100 * v / total).toFixed(1)}%"></i></span><b>${v}</b></div>`).join('')}</div></div>`;
    }).join('');
    const limitations = reports.find(r => r.limitations)?.limitations || [];
    const notClaimed = reports.find(r => r.not_claimed)?.not_claimed || [];
    $('reportFunnel').innerHTML = funnel || 'No processed matches available.';
    $('reportLimits').innerHTML = `
          <div class="card-grid"><div class="card"><h3>Limitations</h3><ul>${limitations.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul></div>
          <div class="card"><h3>Not claimed</h3><ul>${notClaimed.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul></div></div>`;
  }

  /** Open a Lab section: update nav and the Studio context banner, then show Models or the workspace with any focus. */
  async function open(route) {
    const current = ++revision;
    const section = route.section || 'replay';
    const {from, match, clock, player, at, t, step, twin, period, horizon, target} = route.params || {};
    const dataPage = section === 'tracking' || section === 'events';
    $('labTitle').textContent = SECTION_COPY[section][0];
    $('labDescription').textContent = SECTION_COPY[section][1];
    // Lab sections in the Research tab bar keep the moment that is open.
    for (const tab of document.querySelectorAll('#researchTabs a[data-tab^="lab/"]')) {
      tab.href = labHash(tab.dataset.tab.split(' ')[0].slice(4), route.params || {});
    }
    for (const link of document.querySelectorAll('.source-switch a')) {
      link.href = labHash(link.dataset.source, route.params || {});
      if (link.dataset.source === section) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    const context = $('labContext');
    context.hidden = !from && !twin;
    if (twin) {
      const back = twinHash(dataPage ? 'data' : 'twin', {match, period, t, player, target, horizon});
      const time = clock != null ? clockText(clock) : '';
      context.innerHTML = `<span>From Defensive Twin${time ? ` · ${escapeHtml(time)}` : ''}</span>
        <a href="${escapeHtml(back)}">Back to the selected moment</a>`;
    } else if (from) {
      const [m, e] = from.split('/');
      const back = e && /^\d+$/.test(m) ? studioHash(m, e, step || 'evidence', t) : null;
      const time = at || (clock != null ? clockText(clock) : '');
      context.innerHTML = `<span>From Match Studio${time ? ` · ${escapeHtml(time)}` : ''}</span>${back ? `<a href="${escapeHtml(back)}">Back to the episode</a>` : ''}`;
    }
    $('labModels').hidden = section !== 'models';
    $('labMatchData').hidden = !dataPage;
    $('labLegacy').hidden = !LEGACY_VIEW[section];
    if (!dataPage) matchData.close();
    if (!LEGACY_VIEW[section]) {
      if (dataPage) void matchData.open(route);
      if (section === 'models') {
        models ??= renderModels();
        await models;
        if (current !== revision) return;
        const select = $('labTwinResearch')?.querySelector('[data-study-match]');
        const option = select && [...select.options].find(item => item.dataset.matchId === String(match));
        if (option) { select.value = option.value; select.dispatchEvent(new Event('change')); }
      }
      if (workspace) {
        const module = await workspace.catch(() => null);
        if (current === revision) module?.labClose();
      }
      return;
    }
    if (!workspace) workspace = import('./app.js');
    try {
      const module = await workspace;
      if (current !== revision) return;
      await module.labOpen(
        {view: LEGACY_VIEW[section], focus: match || clock != null || player ? {match, clock, player} : null}
      );
    } catch (error) {
      workspace = null;
      if (current === revision) $('bootMessage').textContent = `The workspace could not start: ${error.message}`;
    }
  }

  /** Tell the legacy workspace, if loaded, that the Lab closed (pauses playback). */
  async function close() {
    const current = ++revision;
    matchData.close();
    if (!workspace) return;
    const module = await workspace.catch(() => null);
    if (current === revision) module?.labClose();
  }

  return {open, close};
}
