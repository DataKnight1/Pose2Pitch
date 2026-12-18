/* Model cards: what each model of the match page shows, how far it is checked, and the record behind it. */
import {escapeHtml} from './workspace.js';

/** CSS-safe name of an evidence level, such as partly-supported. */
export const evidenceLevel = card => card.evidence.replaceAll(' ', '-');

/** Cards as HTML, from the model register (`/api/models`); a plain message when it could not load. */
export function modelCardsHtml(cards) {
  if (!cards?.length) return '<p>The model register could not be loaded.</p>';
  return cards.map(card => `<article class="model-card" data-level="${escapeHtml(evidenceLevel(card))}">
    <h3>${escapeHtml(card.name)} <small>${escapeHtml(card.version)}</small></h3>
    <p class="model-evidence">${escapeHtml(card.evidence)}</p><p>${escapeHtml(card.shown_as)}</p>
    <p><strong>Checked:</strong> ${escapeHtml(card.checked)}</p>
    <ul>${card.limits.map(limit => `<li>${escapeHtml(limit)}</li>`).join('')}</ul>
    <p class="model-record">Record: <code>${escapeHtml(card.record)}</code></p></article>`).join('');
}
