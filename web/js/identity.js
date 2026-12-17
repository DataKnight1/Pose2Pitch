// SkillCorner metadata is authoritative; filenames never supply display names.
export function playerName(player) {
  if (!player) return '';
  return `${player.first_name || ''} ${player.last_name || ''}`.trim().replace(/\s+/g, ' ')
    || player.short_name || String(player.player_id ?? player.id ?? '');
}

/** The standalone viewer supplies only badges associated with the opened private files. */
export function teamLogo(teamId) {
  const id = Number(teamId);
  if (!window.posePackage) return `/assets/teams/${id}/logo.svg`;
  return window.posePackage.badges.get(id) || '/assets/common/fallback-team.svg';
}
