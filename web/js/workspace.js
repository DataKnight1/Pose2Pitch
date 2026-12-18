import {playerName} from './identity.js';

/** Lower-case, trimmed text with diacritics removed, for accent-insensitive search; "" for null. */
export function searchText(value) {
  return String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
}

/** True when every query word appears in the player's name, shirt number or position text. */
export function matchesPlayer(player, query) {
  const text = searchText(`${playerName(player)} ${player.number ?? ''} ${player.position_name || player.position_group || ''}`);
  return searchText(query).split(/\s+/).every(word => text.includes(word));
}

/** "mm:ss" -> milliseconds; null when malformed, above maximum, or maximum is not finite. */
export function parseMatchTime(value, maximum) {
  const parts = String(value).trim().match(/^(\d{1,3}):([0-5]\d)$/);
  if (!parts) return null;
  const time = (Number(parts[1]) * 60 + Number(parts[2])) * 1000;
  return Number.isFinite(maximum) && time <= maximum ? time : null;
}

/** Filter players by team and query, then sort by name or by field descending (missing last, ties by name). */
export function reviewPlayers(players, {team = '', query = '', sort = 'distance_m'} = {}) {
  return players.filter(player => (!team || String(player.team_id) === String(team)) && matchesPlayer(player, query))
    .sort((a, b) => {
      if (sort === 'name') return playerName(a).localeCompare(playerName(b));
      const av = a[sort], bv = b[sort];
      if (av == null && bv != null) return 1;
      if (bv == null && av != null) return -1;
      return Number(bv ?? 0) - Number(av ?? 0) || playerName(a).localeCompare(playerName(b));
    });
}

/** Escape &, <, >, " and ' for safe HTML interpolation; "" for null. */
export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
}

/* Period-aware playback clock (docs/architecture.md). `periods` is meta.periods from the API:
   clock_ms = timestamp_ms + clock_offset_ms. The match clock repeats 45:00+ in both
   halves, so a scalar match time is never enough to locate a frame. */
export function clockToMatch(clock, periods = []) {
  for (const p of periods) {
    if (clock >= p.clock_start_ms && clock <= p.clock_end_ms) return {
      period: p.period,
      timestamp_ms: clock - p.clock_offset_ms
    };
  }
  return null;
}

/** Period and match-clock ms -> playback clock (docs/architecture.md); null if the period or time is unknown. */
export function matchToClock(period, timestampMs, periods = []) {
  const p = periods.find(item => Number(item.period) === Number(period));
  return p && Number.isFinite(timestampMs) ? timestampMs + p.clock_offset_ms : null;
}

/** Display label for a period number (halves, extra time, penalties); "—" when unknown. */
export function periodLabel(period) {
  return ({1: '1st Half', 2: '2nd Half', 3: 'ET 1st', 4: 'ET 2nd', 5: 'Penalties'})[Number(period)] || '—';
}

/** "mm:ss", "2H mm:ss" or "P2 mm:ss" -> playback clock; null when outside every period.
    Without a period prefix the earliest period containing that match time is used. */
export function parseSeekTime(value, periods = []) {
  const match = String(value).trim().match(/^(?:(?:P|H)?([1-5])\s*H?\s+)?(\d{1,3}:[0-5]\d)$/i);
  if (!match || !periods.length) return null;
  const ms = parseMatchTime(match[2], Number.MAX_SAFE_INTEGER);
  if (ms == null) return null;
  const candidates = periods.filter(p => (!match[1] || Number(p.period) === Number(match[1]))
    && ms >= p.start_timestamp_ms && ms <= p.end_timestamp_ms);
  return candidates.length ? ms + candidates[0].clock_offset_ms : null;
}
