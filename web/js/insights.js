/* Insights (insights_v1): curated findings with status, evidence and deep links (spec 32 section 3). */
import {api} from './api.js';
import {escapeHtml} from './workspace.js';
import {coverageChart, accuracyChart} from './studio-chart.js';
import {colourFor} from './studio-pitch.js';

const STATUS = {
  validated_internal: ['Validated · internal, 2 matches', 'chip-validated'],
  pre_registered_blocked: ['Pre-registered · blocked', 'chip-blocked'],
  evidence_recorded: ['Pre-registered · evidence recorded', 'chip-experimental'],
  inspection_only: ['Inspection only', 'chip-inspection'],
  experimental: ['Experimental', 'chip-experimental'],
  descriptive: ['Descriptive', 'chip-observed'],
};
const KIND = {research_question: 'Research question', research_result: 'Result', pose_episode: 'Episode · measured pose',
  xy_episode: 'Episode · tracking only', data_quality: 'Data coverage'};

/** Status chip HTML for an insight status key; unknown statuses show the raw key. */
const statusChip = s => `<span class="chip ${STATUS[s]?.[1] || 'chip-status'}">${escapeHtml(STATUS[s]?.[0] || s)}</span>`;

/** Definition list of the card's non-empty facts: observed and model, plus baseline and uncertainty unless compact. */
function facts(card, compact = false) {
  const rows = (compact ? [['Observed', card.observed], ['Model', card.estimate]]
    : [['Observed', card.observed], ['Model', card.estimate], ['Baseline', card.baseline], ['Uncertainty', card.uncertainty]])
    .filter(([, v]) => v);
  return `<dl class="facts">${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${escapeHtml(v)}</dd></div>`).join('')}</dl>`;
}

/** Caption under the featured pose episodes, worded from their status (insight_rule_v2, spec 32 section 3). */
function poseCaption(poseEpisodes, poseStatus) {
  if (!poseEpisodes.length) return '';
  const sampleOnly = Object.values(poseStatus || {}).every(s => s !== 'full');
  const where = sampleOnly ? 'These moments fall inside the only processed pose window. ' : '';
  const text = poseEpisodes.some(c => c.status === 'experimental')
    ? 'Representative case studies under the pre-declared rule (case_rule_v1: three per match, seeded, the same as the post-match reports). They show how the model uses body orientation; they are not evidence that pose improves prediction.'
    : 'They are shown for inspection; none meets the pre-declared case-study gate (case_rule_v1), so no pose claim is made.';
  return `<p class="chart-caption" data-pose-caption>${escapeHtml(where + text)}</p>`;
}

/** Card link buttons; with primary, the first link is styled as the primary action. */
function links(card, primary = false) {
  return `<div class="card-links">${card.links.map((l, i) =>
    `<a class="btn ${primary && i === 0 ? 'btn-primary' : 'btn-small'}" href="${escapeHtml(l.href)}">${escapeHtml(l.label)}</a>`).join('')}</div>`;
}

/** Collapsible limitations and model versions ('' when none); compact cards add why, quality and baseline. */
function limitations(card, compact = false) {
  if (!card.limitations?.length) return '';
  const extra = compact ? `<p><b>Why it matters:</b> ${escapeHtml(card.why_it_matters || '')}</p><p><b>Quality:</b> ${escapeHtml(card.uncertainty || '')}</p>${card.baseline ? `<p><b>Baseline:</b> ${escapeHtml(card.baseline)}</p>` : ''}` : '';
  return `<details class="disclosure"><summary>${compact ? 'Quality, limitations and versions' : 'Limitations and versions'}</summary><div>${extra}<ul>${card.limitations.map(l => `<li>${escapeHtml(l)}</li>`).join('')}</ul>
    <p>${Object.entries(card.model_versions || {}).map(([k, v]) => `${escapeHtml(k)}: <code>${escapeHtml(v)}</code>`).join(' · ')}${card.experiment_id ? ` · record <code>${escapeHtml(card.experiment_id)}</code>` : ''}</p></div></details>`;
}

/** Insight card HTML: status, kind, optional preview canvas and chart, facts, why it matters, limitations, links. */
function cardHtml(card, {chart = '', preview = false, compact = false} = {}) {
  return `<article class="card ${compact ? 'compact' : ''}" data-card="${escapeHtml(card.id)}">
    <div class="card-top">${statusChip(card.status)}<span class="eyebrow">${escapeHtml(KIND[card.kind] || card.kind)}</span></div>
    ${preview && card.preview ? `<canvas class="mini-pitch" data-preview="${escapeHtml(card.id)}" role="img" aria-label="Positions at the start of the engagement"></canvas>` : ''}
    <h3>${escapeHtml(card.headline)}</h3>
    ${chart}
    ${facts(card, compact)}
    ${card.why_it_matters && !compact ? `<p class="why">${escapeHtml(card.why_it_matters)}</p>` : ''}
    ${limitations(card, compact)}
    ${links(card, card.kind.endsWith('episode'))}
  </article>`;
}

/** Static thumbnail of the anchor frame, cropped around defender and carrier (SOURCE positions). */
export function drawPreview(canvas, preview) {
  const dpr = window.devicePixelRatio || 1, r = canvas.getBoundingClientRect();
  if (!r.width) return;
  canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
  const c = canvas.getContext('2d');
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  const L = preview.pitch.length_m, W = preview.pitch.width_m;
  const focus = preview.players.filter(p => p[4] === preview.defender_id || p[4] === preview.carrier_id);
  const cx = focus.length ? focus.reduce((s, p) => s + p[0], 0) / focus.length : 0;
  const cy = focus.length ? focus.reduce((s, p) => s + p[1], 0) / focus.length : 0;
  const spanX = 56, spanY = spanX * r.height / r.width;
  const scale = r.width / spanX;
  const ox = Math.max(-L / 2 - 4 + spanX / 2, Math.min(L / 2 + 4 - spanX / 2, cx));
  const oy = Math.max(-W / 2 - 4 + spanY / 2, Math.min(W / 2 + 4 - spanY / 2, cy));
  /** Pitch metres to canvas CSS px around the crop centre (y up). */
  const p = (x, y) => [r.width / 2 + (x - ox) * scale, r.height / 2 - (y - oy) * scale];
  c.fillStyle = '#0f2a20'; c.fillRect(0, 0, r.width, r.height);
  c.strokeStyle = 'rgba(226,240,233,.4)'; c.lineWidth = 1;
  const [a, b] = p(-L / 2, W / 2), [d, e] = p(L / 2, -W / 2);
  c.strokeRect(a, b, d - a, e - b);
  c.beginPath(); c.moveTo(...p(0, -W / 2)); c.lineTo(...p(0, W / 2)); c.stroke();
  c.beginPath(); c.arc(...p(0, 0), 9.15 * scale, 0, Math.PI * 2); c.stroke();
  for (const s of [-1, 1]) {
    const [x0, y0] = p(s * L / 2, 20.16), [x1, y1] = p(s * (L / 2 - 16.5), -20.16);
    c.strokeRect(Math.min(x0, x1), y0, Math.abs(x1 - x0), y1 - y0);
  }
  for (const [x, y, colour, detected, id] of preview.players) {
    const [px, py] = p(x, y);
    const focal = id === preview.defender_id || id === preview.carrier_id;
    c.beginPath(); c.arc(px, py, focal ? 6 : 4.5, 0, Math.PI * 2);
    c.fillStyle = colourFor(colour || '#9fb3c0', detected ? 1 : .5); c.fill();
    c.lineWidth = 1.2; c.strokeStyle = 'rgba(5,8,10,.9)'; c.stroke();
    if (focal) {
      c.beginPath();
      c.arc(px, py, 9, 0, Math.PI * 2);
      c.lineWidth = 2;
      c.strokeStyle = id === preview.defender_id ? '#c39bff' : '#e9eff3';
      c.stroke();
    }
  }
  if (preview.ball) {
    const [bx, by] = p(preview.ball.x, preview.ball.y);
    c.beginPath(); c.arc(bx, by, 3, 0, Math.PI * 2); c.fillStyle = '#fff'; c.fill(); c.strokeStyle = '#05080a'; c.stroke();
  }
}

/** Insights view controller: fetches /api/insights on first open and renders the findings sections. */
export function createInsights({navigate}) {
  let loaded = null, data = null;
  const status = document.getElementById('insightsStatus'), content = document.getElementById('insightsContent');

  /** Render the hero, then the question, results, episode and coverage sections with their charts and previews. */
  function render(body) {
    data = body;
    const cards = body.cards;
    const question = cards.find(c => c.kind === 'research_question');
    const results = cards.filter(c => c.kind === 'research_result');
    const poseEpisodes = cards.filter(c => c.kind === 'pose_episode');
    const xyEpisodes = cards.filter(c => c.kind === 'xy_episode');
    const coverage = cards.find(c => c.kind === 'data_quality');
    const featured = poseEpisodes[0] || xyEpisodes[0];
    document.getElementById('heroActions').innerHTML = [
      featured ? `<a class="btn btn-primary" href="${escapeHtml(featured.links[0].href)}">Watch the featured episode</a>` : '',
      '<a class="btn" href="#/lab/models">How the evidence is built</a>',
    ].join('');
    const poseText = Object.entries(body.pose_status || {}).map(([m, s]) => `${m}: ${s === 'sample' ? 'official 12 s sample' : s}`).join(' · ') || 'store not available';
    document.getElementById('heroFacts').innerHTML = [
      ['Matches', '2 · A-League (SkillCorner Open Data)'], ['Tracking', '10 Hz, full matches'], ['Body pose', poseText],
      ['Pose question', question ? STATUS[question.status]?.[0] : '—'],
    ].map(([k, v]) => `<div><dt>${k}</dt><dd>${escapeHtml(v)}</dd></div>`).join('');

    let html = '';
    if (question) {
      html += `<section aria-labelledby="sec-question"><div class="section-head"><h2 id="sec-question">The research question</h2><p>Generated from the experiment registry; status is not editorial.</p></div>
        <article class="card card-feature" data-card="${escapeHtml(question.id)}">
          <div>
            <div class="card-top">${statusChip(question.status)}<span class="eyebrow">Research question</span></div>
            <h3 style="margin:12px 0">${escapeHtml(question.headline)}</h3>
            ${facts(question)}
            <p class="why" style="margin-top:12px">${escapeHtml(question.why_it_matters)}</p>
          </div>
          <div class="feature-side">
            <p class="eyebrow">Where the model can be inspected today</p>
            ${poseEpisodes.length ? poseEpisodes.map(c => `<a class="btn" href="${escapeHtml(c.links[0].href)}/compare">${escapeHtml(c.headline)}</a>`).join('') : '<p class="chart-caption">No episode with measured pose is available.</p>'}
            ${poseCaption(poseEpisodes, body.pose_status)}
            ${limitations(question)}
            ${links({...question, links: question.links.filter(l => !l.href.startsWith('#/studio'))})}
          </div>
        </article></section>`;
    }
    if (results.length) {
      html += `<section aria-labelledby="sec-results"><div class="section-head"><h2 id="sec-results">What tracking alone already shows</h2><p>Held-out on the other match (leave-one-match-out).</p></div>
        <div class="card-grid fit">${results.map(c => cardHtml(c, {chart: `<div data-chart="${escapeHtml(c.id)}"></div>`})).join('')}</div></section>`;
    }
    if (poseEpisodes.length || xyEpisodes.length) {
      html += `<section aria-labelledby="sec-episodes"><div class="section-head"><h2 id="sec-episodes">Moments to open</h2><p>Selection rule ${escapeHtml(body.rule || 'insight_rule_v2')}: the pose case studies (or the earliest inspection-only episodes), then one engagement per attack that led to a shot.</p></div>
        <div class="card-grid">${[...poseEpisodes, ...xyEpisodes].map(c => cardHtml(c, {preview: true, compact: true})).join('')}</div></section>`;
    }
    if (coverage) {
      const funnel = (coverage.chart?.rows || []).map(row => {
        const total = row.n || 1;
        return `<div><p class="eyebrow" style="margin:8px 0">Match ${row.match_id} · ${row.n} engagement anchors</p><div class="funnel">${Object.entries(row.funnel).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
          `<div class="funnel-row ${k === 'eligible' ? 'eligible' : ''}"><span>${escapeHtml(k.replace(/_/g, ' '))}</span><span class="funnel-bar"><i style="width:${(100 * v / total).toFixed(1)}%"></i></span><b>${v}</b></div>`).join('')}</div></div>`;
      }).join('');
      html += `<section aria-labelledby="sec-coverage"><div class="section-head"><h2 id="sec-coverage">How much data can answer the question</h2></div>
        ${cardHtml(coverage, {chart: `<div>${funnel}</div>`})}</section>`;
    }
    content.innerHTML = html;
    for (const c of results) {
      const holder = content.querySelector(`[data-chart="${CSS.escape(c.id)}"]`);
      if (holder && c.chart?.kind === 'coverage') holder.append(coverageChart(c.chart.series, c.chart.target));
      if (holder && c.chart?.kind === 'accuracy') holder.append(accuracyChart(c.chart.series));
    }
    drawPreviews();
  }

  /** Redraw every episode-card thumbnail from the loaded data (no-op before load). */
  function drawPreviews() {
    if (!data) return;
    for (const canvas of content.querySelectorAll('[data-preview]')) {
      const card = data.cards.find(c => c.id === canvas.dataset.preview);
      if (card?.preview) drawPreview(canvas, card.preview);
    }
  }

  /** Fetch and render the insights, noting a missing match store; on failure show the error with Retry. */
  async function load() {
    status.hidden = false;
    status.className = 'state-block';
    status.textContent = 'Loading findings…';
    try {
      const body = await api.insights();
      status.hidden = true;
      if (!body.store_available) {
        status.hidden = false;
        status.textContent = 'The processed match store is not available: only experiment records are shown. Run the data pipeline to open episodes.';
      }
      render(body);
    } catch (error) {
      loaded = null;
      status.className = 'state-block error';
      status.innerHTML = `Findings could not be loaded: ${escapeHtml(error.message)} <br/><button class="btn" type="button" id="insightsRetry">Retry</button>`;
      document.getElementById('insightsRetry').addEventListener('click', () => { loaded = load(); });
    }
  }

  window.addEventListener('resize', () => { if (!document.getElementById('insightsView').hidden) drawPreviews(); });
  /** open() loads the findings on first call or after a failure, otherwise only redraws thumbnails. */
  return {open() { if (!loaded) loaded = load(); else drawPreviews(); }, navigate};
}
