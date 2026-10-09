import {playerName} from './identity.js';

export function searchText(value) {
  return String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
}

export function matchesPlayer(player, query) {
  const text = searchText(`${playerName(player)} ${player.number ?? ''} ${player.position_name || player.position_group || ''}`);
  return searchText(query).split(/\s+/).every(word => text.includes(word));
}

export function parseMatchTime(value, maximum) {
  const parts = String(value).trim().match(/^(\d{1,3}):([0-5]\d)$/);
  if (!parts) return null;
  const time = (Number(parts[1]) * 60 + Number(parts[2])) * 1000;
  return Number.isFinite(maximum) && time <= maximum ? time : null;
}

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

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
}
