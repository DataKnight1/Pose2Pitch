// SkillCorner metadata is authoritative; filenames never supply display names.
export function playerName(player) {
  if (!player) return '';
  return `${player.first_name || ''} ${player.last_name || ''}`.trim().replace(/\s+/g, ' ')
    || player.short_name || String(player.player_id ?? player.id ?? '');
}
