/* One account for the pitch, tactical board and local speech synthesis. */
const verbs = {
  recovery_press: 'tracked back to press', counter_press: 'counter-pressed',
  pressing: 'pressed', pressure: 'put pressure on',
};
const endings = {
  shot: 'got a shot away', clearance: 'cleared the ball', possession_loss: 'lost possession',
  foul_suffered: 'won a foul', pass: 'played a pass',
};
/** Keep compound surnames intact and remove initials only from abbreviated player names. */
export const coachName = (person, fallback) => person?.last_name ||
  person?.short_name?.replace(/^(?:[A-Z]\.\s*)+/, '') || fallback;

/** Describe the next possession separately. An unsuccessful pass alone does not establish a regain. */
function outcome(bundle, carrier) {
  const {carrier_possession: possession, next_possession: next} = bundle.next_action || {};
  const event = possession && bundle.events?.find(e => e.event_id === possession.event_id);
  const recipient = coachName(bundle.players?.[event?.targeted_id], '');
  const to = recipient ? ` to ${recipient}` : '';
  let action = endings[possession?.end_type];
  if (possession?.end_type === 'pass') {
    if (event?.pass_outcome === 'successful') action = recipient ? `found ${recipient}` : 'completed a pass';
    else if (event?.pass_outcome === 'unsuccessful') action = `missed a pass${to}`;
    else action = `played a pass${to}`;
  }
  const phrases = action ? [`${carrier} ${action}.`] : [];
  const receiver = bundle.players?.[next?.player_id];
  if (receiver && receiver.team_id != null && receiver.team_id === bundle.actors.defender?.team_id) {
    phrases.push(`${coachName(receiver, 'The defending team')} won the ball back.`);
  } else if (receiver && event?.pass_outcome !== 'successful') {
    phrases.push(`${coachName(receiver, 'Another player')} had the ball next.`);
  }
  return phrases.join(' ') || 'The next action is unclear in the recorded sequence.';
}

/** Start with the first comparable sample during this possession, falling back to the engagement anchor. */
export function comparisonSample(bundle) {
  const start = bundle.anchor_timestamp_ms, end = bundle.next_action?.carrier_possession?.end_t;
  if (!Number.isFinite(end)) return bundle.summary?.anchor;
  return bundle.focal?.find(row => row.t >= start && row.t <= end
    && Number.isFinite(row.t_pose_s) && Number.isFinite(row.t_xy_s)) || bundle.summary?.anchor;
}

/** Separate the recorded sequence from the selected frame's model estimate. */
export function coachStory(bundle, row = comparisonSample(bundle)) {
  const defender = coachName(bundle.actors.defender, 'The defender');
  const carrier = coachName(bundle.actors.carrier, 'the ball carrier');
  const pass = bundle.key_moments?.pass;
  const delivery = pass && bundle.events?.find(e => e.player_id === pass.player_id && e.end_t === pass.end_t
    && e.end_type === 'pass' && e.targeted_id === bundle.actors.carrier?.player_id);
  const passer = coachName(bundle.players?.[pass?.player_id], 'a teammate');
  const reception = delivery?.pass_outcome === 'successful' ? `${carrier} received a pass from ${passer}. ` : '';
  const anchor = bundle.summary?.anchor;
  const position = anchor?.goal_side == null ? '' : anchor.goal_side
    ? ' from a goal-side position' : ' from outside the direct line to goal';
  const duel = `${defender} ${verbs[bundle.subtype] || 'engaged'} ${carrier}${position}.`;
  const resolved = row?.facing?.status === 'resolved' && Number.isFinite(row.facing.confidence);
  const compared = resolved && Number.isFinite(row.t_pose_s) && Number.isFinite(row.t_xy_s);
  const question = `Could ${defender} protect the route to goal as ${carrier} took possession?`;
  const cover = row?.cover_point
    ? `Watch the diamond between ${carrier} and goal. It marks where ${defender} could provide cover.`
    : 'There is no cover point for this frame.';
  const turn = compared
    ? Math.abs(row.t_pose_s - row.t_xy_s) < .005
      ? 'Both models give nearly the same time to get there.'
      : `Accounting for the turn puts ${defender} ${row.t_pose_s > row.t_xy_s ? 'later' : 'earlier'} at cover`
        + ' than tracking alone suggests.'
    : 'The pose data cannot support a comparison of the turn at this moment.';
  const scan = resolved && Number.isFinite(row.facing.head_deg)
    ? `Follow the dashed line on the tactical board. Could ${defender} check behind while keeping the ball in view? `
      + 'Head direction alone cannot confirm a scan or what the player saw.'
    : 'Head direction is unavailable here. The tracking positions alone cannot tell us whether the defender scanned.';
  const first = reception && bundle.key_moments.reception > bundle.anchor_timestamp_ms;
  const play = first ? `${defender} pressed${position} before ${carrier} received the pass from ${passer}.`
    : reception + duel;
  return {question, play, result: outcome(bundle, carrier), cover, turn, scan};
}
