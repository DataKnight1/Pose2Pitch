/* Research Lab (ux_v2): full-match workspace, physical demand, native readers, models & provenance.
   The legacy workspace (app.js, Three.js) is imported only when one of its sections opens. */
import {api} from './api.js';
import {escapeHtml} from './workspace.js';

const LEGACY_VIEW = {replay: 'workspace', demand: 'metrics', readers: 'readers'};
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

  /** Fetch provenance and match reports; render experiments, eligibility funnels, versions, lineage and limitations. */
  async function renderModels() {
    const box = $('labModelsContent');
    box.className = 'state-block';
    box.textContent = 'Loading provenance…';
    try {
      const [prov, matches] = await Promise.all([api.provenance(), api.matches().catch(() => [])]);
      const reports = await Promise.all(
        matches.map(m => api.report(m.match_id).catch(error => ({error: error.message, match: {match_id: m.match_id}})))
      );
      /** Status chip HTML: completed, superseded, smoke run (not evidence), or the recorded/pre-registered status. */
      const statusChip = e => e.status === 'completed' && !e.superseded && !e.not_evidence ? '<span class="chip chip-validated">completed</span>'
        : e.superseded ? '<span class="chip chip-status">superseded</span>'
          : e.not_evidence ? '<span class="chip chip-blocked">smoke run · not evidence</span>'
            : `<span class="chip chip-blocked">${escapeHtml(e.status || 'pre-registered')}</span>`;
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
      box.className = '';
      box.innerHTML = `
        <section aria-labelledby="lab-exp"><h2 id="lab-exp">Experiments</h2>
          <p class="chart-caption">Pre-registered hypotheses are committed before results; blocked runs refuse partial pose data.</p>
          <div class="data-table-wrap"><table class="data-table"><thead><tr><th>Experiment</th><th>Status</th><th>Commit</th><th>Record</th></tr></thead><tbody>
          ${prov.experiments.map(e => `<tr><td><code>${escapeHtml(e.experiment_id)}</code></td><td>${statusChip(e)}</td><td><code>${escapeHtml((e.git_commit || '—').slice(0, 7))}</code>${e.dirty_worktree ? ' (dirty)' : ''}</td><td>${escapeHtml(e.path)}</td></tr>`).join('')}
          </tbody></table></div></section>
        <section aria-labelledby="lab-funnel"><h2 id="lab-funnel">Case-study eligibility (case_rule_v1)</h2>
          <p class="chart-caption">Every engagement anchor and the first gate it fails. The rule was declared before looking at the data and is never relaxed.</p>${funnel}</section>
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
          <div class="card-grid"><div class="card"><h3>Limitations</h3><ul>${limitations.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul></div>
          <div class="card"><h3>Not claimed</h3><ul>${notClaimed.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul></div></div></section>`;
    } catch (error) {
      models = null;
      box.className = 'state-block error';
      box.innerHTML = `Provenance could not be loaded: ${escapeHtml(error.message)} <br/><button class="btn" type="button" id="labRetry">Retry</button>`;
      $('labRetry').addEventListener('click', () => { models = renderModels(); });
    }
  }

  /** Open a Lab section: update nav and the Studio context banner, then show Models or the workspace with any focus. */
  async function open(route) {
    const section = route.section || 'replay';
    for (const link of document.querySelectorAll('.lab-nav a')) {
      if (link.dataset.lab === section) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    }
    const {from, match, clock, player, at} = route.params || {};
    const context = $('labContext');
    context.hidden = !from;
    if (from) {
      const [m, e] = from.split('/');
      context.innerHTML = `Opened from Match Studio: match ${escapeHtml(m)}, episode ${escapeHtml(e || '')}${at ? ` at ${escapeHtml(at)}` : clock != null ? `, ${escapeHtml(clockText(clock))}` : ''}; the focal defender is selected.${e ? `<a href="#/studio/${encodeURIComponent(m)}/${encodeURIComponent(e)}/evidence">Back to the episode</a>` : ''}`;
    }
    $('labModels').hidden = section !== 'models';
    $('labLegacy').hidden = section === 'models';
    if (section === 'models') {
      if (!models) models = renderModels();
      return;
    }
    if (!workspace) workspace = import('./app.js');
    try {
      const module = await workspace;
      await module.labOpen(
        {view: LEGACY_VIEW[section], focus: match || clock != null || player ? {match, clock, player} : null}
      );
    } catch (error) {
      workspace = null;
      $('bootMessage').textContent = `The workspace could not start: ${error.message}`;
    }
  }

  /** Tell the legacy workspace, if loaded, that the Lab closed (pauses playback). */
  async function close() {
    if (workspace) (await workspace).labClose?.();
  }

  return {open, close};
}
