/* Insights (insights_v1): curated findings with status, evidence and deep links (docs/user-guide.md). */
import {api} from './api.js';
import {arenaHash} from './router.js';
import {escapeHtml} from './workspace.js';
import {coverageChart, accuracyChart} from './studio-chart.js';
import {colourFor} from './studio-pitch.js';

const STATUS = {
  validated_internal: ['Validated inside these 2 matches', 'chip-validated'],
  pre_registered_blocked: ['Pre-registered, blocked', 'chip-blocked'],
  evidence_recorded: ['Pre-registered, evidence recorded', 'chip-experimental'],
  inspection_only: ['Inspection only', 'chip-inspection'],
  experimental: ['Experimental', 'chip-experimental'],
  descriptive: ['Descriptive', 'chip-observed'],
};
const KIND = {research_question: 'Research question', research_result: 'Result', pose_episode: 'Episode with measured pose',
  xy_episode: 'Episode, tracking only', data_quality: 'Data coverage'};

/** Present the one-second finding from the recorded comparison, retaining count and uncertainty. */
function engagementStudy(study) {
  if (!study?.folds?.length) return '';
  /** Show the signed error difference in millimetres. */
  const signedMM = n => !Number.isFinite(n) ? 'Unavailable' : `${n > 0 ? '+' : ''}${(n * 1000).toFixed(1)} mm`;
  const headline = study.consistent_improvement
    ? 'Adding posture reduced one-second displacement error in both held-out matches.'
    : 'Adding posture did not improve one-second displacement prediction on these engagements.';
  const rows = study.folds.map(fold => `<div><dt>Match ${escapeHtml(String(fold.match_id))}</dt>
    <dd>${signedMM(fold.delta_m)} over ${fold.n} episodes<br/>
    <small>Paired 95% interval ${fold.ci95_m?.map(signedMM).join(' to ') || 'Unavailable'}</small></dd></div>`).join('');
  return `<article class="card-feature research-note" data-engagement-study>
    <div class="card-top"><span class="chip chip-experimental">Exploratory, full pose archives</span></div>
    <p class="finding-lead">${headline}</p>
    <dl class="facts">${rows}</dl>
    <p class="chart-caption">Change in mean displacement error from adding posture to causal tracking.
      Positive values mean higher error.</p>
    <div class="card-links"><a class="btn btn-small" href="#/lab/models">Compare the models</a>
      <a class="btn btn-small" href="#/twin">Open Defensive Twin</a></div>
    </article>`;
}

/** Status chip HTML for an insight status key; unknown statuses show the raw key. */
const statusChip = s => `<span class="chip ${STATUS[s]?.[1] || 'chip-status'}">${escapeHtml(STATUS[s]?.[0] || s)}</span>`;

/** Definition list of the card's non-empty facts: observed and model, plus baseline and uncertainty unless compact. */
function facts(card, compact = false) {
  const rows = (compact ? [['Observed', card.observed], ['Model', card.estimate]]
    : [['Observed', card.observed], ['Model', card.estimate], ['Baseline', card.baseline], ['Uncertainty', card.uncertainty]])
    .filter(([, v]) => v);
  return `<dl class="facts">${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${escapeHtml(v)}</dd></div>`).join('')}</dl>`;
}

/** Caption under the featured pose episodes, worded from their status (insight_rule_v2, docs/user-guide.md). */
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

/** Draw source positions around the focal players, or fit the full tracking pitch. */
export function drawPreview(canvas, preview, {fullPitch = false} = {}) {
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
  const scale = fullPitch ? Math.min(r.width / (L + 8), r.height / (W + 8)) : r.width / spanX;
  const ox = fullPitch ? 0 : Math.max(-L / 2 - 4 + spanX / 2, Math.min(L / 2 + 4 - spanX / 2, cx));
  const oy = fullPitch ? 0 : Math.max(-W / 2 - 4 + spanY / 2, Math.min(W / 2 + 4 - spanY / 2, cy));
  /** Pitch metres to canvas CSS px around the crop centre (y up). */
  const p = (x, y) => [r.width / 2 + (x - ox) * scale, r.height / 2 - (y - oy) * scale];
  c.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--turf-1').trim() || '#0d3a2c';
  c.fillRect(0, 0, r.width, r.height);
  c.strokeStyle = 'rgba(226,240,233,.4)'; c.lineWidth = 1;
  const [a, b] = p(-L / 2, W / 2), [d, e] = p(L / 2, -W / 2);
  c.strokeRect(a, b, d - a, e - b);
  c.beginPath(); c.moveTo(...p(0, -W / 2)); c.lineTo(...p(0, W / 2)); c.stroke();
  c.beginPath(); c.arc(...p(0, 0), 9.15 * scale, 0, Math.PI * 2); c.stroke();
  for (const s of [-1, 1]) {
    const [x0, y0] = p(s * L / 2, 20.16), [x1, y1] = p(s * (L / 2 - 16.5), -20.16);
    c.strokeRect(Math.min(x0, x1), y0, Math.abs(x1 - x0), y1 - y0);
  }
  for (const [x, y, colour, detected, id, number] of preview.players) {
    const [px, py] = p(x, y);
    const focal = id === preview.defender_id || id === preview.carrier_id;
    c.beginPath(); c.arc(px, py, focal ? 6 : 4.5, 0, Math.PI * 2);
    c.fillStyle = colourFor(colour || '#9fb3c0', detected ? 1 : .5); c.fill();
    c.lineWidth = 1.2; c.strokeStyle = detected ? 'rgba(5,8,10,.9)' : '#a8b5be';
    c.setLineDash(detected ? [] : [3, 3]); c.stroke(); c.setLineDash([]);
    if (focal) {
      c.beginPath();
      c.arc(px, py, 9, 0, Math.PI * 2);
      c.lineWidth = 2;
      c.strokeStyle = id === preview.defender_id ? '#c39bff' : '#f4f6ec';
      c.stroke();
    }
    if (fullPitch && number != null) {
      c.font = '600 10px system-ui'; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.lineWidth = 2; c.strokeStyle = '#05080a'; c.fillStyle = '#e9eff3';
      c.strokeText(number, px, py - 11); c.fillText(number, px, py - 11);
    }
  }
  if (preview.ball) {
    const [bx, by] = p(preview.ball.x, preview.ball.y);
    c.beginPath(); c.arc(bx, by, 3, 0, Math.PI * 2); c.fillStyle = '#fff'; c.fill();
    c.strokeStyle = fullPitch && preview.ball.is_detected === false ? '#a8b5be' : '#05080a';
    c.setLineDash(fullPitch && preview.ball.is_detected === false ? [2, 2] : []); c.stroke(); c.setLineDash([]);
  }
}

/** Two synchronized schematic perspectives of the same invented stance, clearly separated from measured data. */
function conceptComparison() {
  const pitch = '<path d="M65 278 300 172 535 278 300 385Z M183 225 418 332 M418 225 183 332" fill="none" stroke="var(--xy)" stroke-opacity=".2"/><ellipse cx="300" cy="278" rx="54" ry="24" fill="none" stroke="var(--xy)" stroke-opacity=".25"/>';
  return `<div class="concept-comparison">
    <div class="concept-pane"><h3><i class="swatch swatch-xy"></i>XY tracking <small>10 Hz, position</small></h3>
      <svg viewBox="0 0 600 410" role="img" aria-label="Conceptual tracking diagram: a position point and direction vector on a pitch">
        ${pitch}<path class="concept-trajectory" d="M90 318q105 23 210-40" fill="none" stroke="var(--xy)" stroke-opacity=".6"/>
        <path d="m300 278 70-86m-23 9 23-9-6 25" fill="none" stroke="var(--xy)" stroke-width="2"/>
        <circle cx="300" cy="278" r="8" fill="var(--xy)"/><circle cx="300" cy="278" r="20" fill="none" stroke="var(--xy)" stroke-opacity=".3"/>
        <path d="M300 278v67m0-67-70-30" stroke="var(--text-3)" stroke-dasharray="2 5"/>
        <text x="281" y="365" fill="var(--text-3)" font-size="11">x / y</text>
      </svg></div>
    <div class="concept-pane"><h3><i class="swatch swatch-pose"></i>3D body pose <small>25 Hz, body shape</small></h3>
      <svg viewBox="0 0 600 410" role="img" aria-label="Conceptual pose diagram: an articulated defensive stance and body axes on the same pitch">
        ${pitch}<g transform="translate(10 -45)">
        <path d="m272 136-26 53 10 74 62 1 20-84-29-37z" fill="var(--pose-soft)" stroke="var(--pose)" stroke-opacity=".25"/>
        <ellipse cx="291" cy="104" rx="18" ry="23" fill="var(--pose-soft)" stroke="var(--pose)" stroke-opacity=".6"/>
        <path d="m291 127-5 25-34 18-39 44-39 15m112-77 40 17 42 41 49-8m-131-50 1 94m-27 10 54-1m-54 1-41 47-19 71m114-119 40 44 34 65" fill="none" stroke="var(--pose)" stroke-width="2"/>
        <g fill="var(--pose)"><circle cx="286" cy="152" r="3"/><circle cx="252" cy="170" r="3"/><circle cx="326" cy="169" r="3"/><circle cx="213" cy="214" r="3"/><circle cx="368" cy="210" r="3"/><circle cx="260" cy="256" r="3"/><circle cx="314" cy="255" r="3"/><circle cx="219" cy="303" r="3"/><circle cx="354" cy="299" r="3"/><circle cx="200" cy="374" r="3"/><circle cx="388" cy="364" r="3"/></g>
        <path d="m286 201 70-49m-70 49-47-17" stroke="var(--text)" stroke-opacity=".65" stroke-dasharray="4 6"/>
        </g></svg></div>
    <div class="concept-caption"><span>Tracking records location and movement. Body pose adds an articulated configuration — with uncertainty and unresolved facing kept explicit.</span><small>Conceptual diagrams, not match observations.<br/>Head direction does not establish awareness.</small></div>
  </div>`;
}

/** Display conversions of existing chart proportions only; no new analytical measurement or aggregation. */
function findingNumbers(card) {
  const kind = card.chart?.kind;
  return `<div class="finding-numbers">${(card.chart?.series || []).map(row => {
    const value = kind === 'coverage' ? row.value : kind === 'accuracy' ? row.model : null;
    if (!Number.isFinite(value)) return '';
    return `<div class="finding-number"><strong>${(value * 100).toFixed(2)}<span>%</span></strong><small>Match ${escapeHtml(row.label)}<br/>${kind === 'coverage' ? 'Chart estimate, coverage at 1 s' : 'Chart estimate, tracking top-1'}</small></div>`;
  }).join('')}</div>`;
}

/** Insights controller: the existing payload becomes three editorial exhibits without changing curation or evidence. */
export function createInsights({navigate}) {
  let loaded = null, data = null, matchList = null;
  const status = document.getElementById('insightsStatus'), content = document.getElementById('insightsContent');
  const sourceFacts = document.getElementById('heroFacts');
  const sourceNotes = sourceFacts.closest('.discover-sources');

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
    const poseText = Object.entries(body.pose_status || {}).map(([m, s]) => `${m}: ${s === 'sample' ? 'official 12 s sample' : s}`).join(' · ') || 'store not available';
    sourceFacts.innerHTML = [
      ['Supported matches', '2, from SkillCorner Open Data'],
      ['XY tracking', body.store_available ? '10 Hz, match store available' : '10 Hz, store unavailable'],
      ['3D body pose', `25 Hz. ${poseText}`],
      ['Research status', body.engagement_study?.folds?.length ? 'Exploratory, matched engagements'
        : question ? STATUS[question.status]?.[0] || question.status : 'Unavailable'],
    ].map(([k, v]) => `<div><dt>${k}</dt><dd>${escapeHtml(v)}</dd></div>`).join('');

    let html = '<section class="chapter chapter-blind" aria-labelledby="findingsTitle">';
    const study = engagementStudy(body.engagement_study);
    if (study) html += study;
    if (question) {
      if (study) html += '<details class="disclosure concept-disclosure"><summary>Earlier pose and tracking studies</summary>';
      html += `<article class="card-feature research-note" data-card="${escapeHtml(question.id)}">
          <div class="card-top">${statusChip(question.status)}</div>
          <p class="finding-lead">${escapeHtml(question.estimate || question.observed || question.headline)}</p>
          <details class="disclosure finding-context"><summary>Research design and uncertainty</summary><div>
            ${facts({...question, estimate: null})}
            <p>${escapeHtml(question.why_it_matters || '')}</p>
            ${limitations(question)}
            ${links(question)}
          </div></details>
        </article>`;
      if (study) html += '</details>';
    }
    html += `<details class="disclosure concept-disclosure"><summary>How tracking and 3D pose differ</summary>
      ${conceptComparison()}</details></section>`;
    if (featured) {
      const others = [...poseEpisodes, ...xyEpisodes].filter(card => card.id !== featured.id);
      html += `<section class="chapter chapter-moment" aria-labelledby="sec-episodes">
        <header class="chapter-head">
          <h2 class="chapter-title" id="sec-episodes">Replay a defensive episode</h2>
        </header>
        <article class="featured-replay" data-card="${escapeHtml(featured.id)}">
          <figure class="moment-frame">
            ${featured.preview ? `<canvas class="mini-pitch" data-preview="${escapeHtml(featured.id)}" role="img" aria-label="Source tracking positions at the start of the featured engagement"></canvas>` : '<div class="state-block">Pitch preview unavailable</div>'}
            ${featured.preview ? '<figcaption><span class="preview-role defender">Defender</span><span class="preview-role">Ball carrier</span><span>Dashed outlines show extrapolated positions</span></figcaption>' : ''}
          </figure>
          <div class="moment-caption">
            <div class="card-top">${statusChip(featured.status)}</div>
            <h3>${escapeHtml(featured.headline)}</h3>
            <a class="btn btn-primary" href="${escapeHtml(featured.links[0].href)}">Explore this episode</a>
            <div class="moment-facts">${facts(featured)}</div>
            ${limitations(featured)}
          </div>
        </article>
        ${poseCaption(poseEpisodes, body.pose_status)}
        ${others.length ? `<details class="episode-library"><summary>${others.length} more curated episodes</summary><div class="episode-list">${others.map(c => cardHtml(c, {preview: true, compact: true})).join('')}</div></details>` : ''}
      </section>`;
    }
    html += `<section class="chapter chapter-evidence" aria-labelledby="sec-results">
      <header class="chapter-head">
        <h2 class="chapter-title" id="sec-results">Tracking-only baselines</h2>
        <p class="evidence-intro">Held-out results, uncertainty and data coverage for the two matches.</p>
      </header>
      ${results.map((c, i) => `<details class="finding-exhibit" name="research-findings" data-card="${escapeHtml(c.id)}" ${i === 0 ? 'open' : ''}>
        <summary><span>${escapeHtml(c.headline)}</span>${statusChip(c.status)}</summary>
        <div class="finding-body"><div class="finding-visual">${findingNumbers(c)}<div data-chart="${escapeHtml(c.id)}"></div></div>
          <div>${facts(c)}<p class="why">${escapeHtml(c.why_it_matters || '')}</p>${limitations(c)}${links(c)}</div></div>
      </details>`).join('')}`;
    if (coverage) {
      const funnel = (coverage.chart?.rows || []).map(row => {
        const total = row.n || 1;
        return `<div><p class="funnel-title">Match ${row.match_id}: ${row.n} engagement anchors</p><div class="funnel">${Object.entries(row.funnel).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
          `<div class="funnel-row ${k === 'eligible' ? 'eligible' : ''}"><span>${escapeHtml(k.replace(/_/g, ' '))}</span><span class="funnel-bar"><i style="width:${(100 * v / total).toFixed(1)}%"></i></span><b>${v}</b></div>`).join('')}</div></div>`;
      }).join('');
      html += `<details class="coverage-exhibit"><summary>How much data can answer the question</summary>
        ${cardHtml(coverage, {chart: `<div>${funnel}</div>`})}</details>`;
    }
    html += `<div class="chapter-closing"><a href="#/lab/models">Inspect models and provenance</a></div></section>`;
    content.innerHTML = html;
    sourceNotes.hidden = false;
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
      sourceFacts.innerHTML = '<div><dt>Source status</dt><dd>Unavailable. Findings could not be loaded.</dd></div>';
      sourceNotes.hidden = false;
      status.className = 'state-block error';
      status.innerHTML = `Findings could not be loaded: ${escapeHtml(error.message)} <br/><button class="btn" type="button" id="insightsRetry">Retry</button>`;
      document.getElementById('insightsRetry').addEventListener('click', () => { loaded = load(); });
    }
  }

  /** Offer every processed match as a direct entry to the pitch, independently of the findings. */
  async function loadMatches() {
    const host = document.getElementById('arenaMatches');
    try {
      const matches = await api.matches();
      host.innerHTML = matches.map(m => {
        const day = new Date(m.date_time);
        const date = Number.isNaN(day.getTime()) ? '' : day.toLocaleDateString('en-GB',
          {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
        const played = m.home_score != null && m.away_score != null;
        return `<a class="arena-match" href="${escapeHtml(arenaHash({match: m.match_id}))}">
          <span class="arena-match-teams"><span>${escapeHtml(m.home_team_name)}</span>
            <b>${played ? `${Number(m.home_score)}–${Number(m.away_score)}` : 'v'}</b>
            <span>${escapeHtml(m.away_team_name)}</span></span>
          <span class="arena-match-enter">${escapeHtml(date)} <span>Enter the pitch</span></span></a>`;
      }).join('') || 'No processed match is available.';
    } catch (error) {
      matchList = null;
      host.textContent = `Matches could not be loaded. ${error.message}`;
    }
  }

  window.addEventListener('resize', () => { if (!document.getElementById('insightsView').hidden) drawPreviews(); });
  content.addEventListener('toggle', drawPreviews, true);
  return {
    /** Load the findings on first use or after a failure, otherwise only redraw the thumbnails. */
    open() { if (!loaded) loaded = load(); else drawPreviews(); },
    /** Offer the matches on the cover. */
    openMatches() { matchList ??= loadMatches(); },
    navigate,
  };
}
