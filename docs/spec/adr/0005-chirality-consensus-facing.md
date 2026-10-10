# ADR-0005: Chirality-Consensus Facing Resolver (facing_v2)

- **Status:** Accepted (EXPERIMENTAL metric; thresholds provisional)
- **Date:** 2026-10-10
- **Supersedes:** the resolver hierarchy in ADR-0002 (principle retained)

## Context

ADR-0002 required a conservative resolver for the 180-degree ambiguity of a
shoulder/hip axis. The implementation (`resolve_body_facing`, v0.1):

1. discarded joint chirality by folding the axis to 0–180°;
2. fell back to "ball proximity" — picking the candidate pointing at the ball — and the
   DRS then scored *alignment to the ball*, a circular construction;
3. returned a numeric heading for `unresolved_axis`.

SkillCorner joints are labelled left/right, and the upstream helper
`src/features/pose_orientation.py` defines facing as the left→right shoulder axis
rotated +90°. On the official sample (4,953 player-frames) shoulder chirality agrees
with hip chirality 99.9 % (<45°, zero opposite) and with the label-free head direction
(nose − ear midpoint) 98.2 % (zero opposite); see
[source audit §7](../../audit/SKILLCORNER_DATA_AUDIT.md).

## Decision

`app/orientation.py::resolve_facing` (`facing_v2`):

- Signals (XY only, pose z is relative): shoulder chirality, hip chirality, and a
  label-free head direction (nose − ear midpoint; fallback nose − neck, which agrees
  with it 99.7 % on the sample).
- Gates per signal: both joints present and finite; `p90_mae_cm` known and
  ≤ 15 cm (upstream default) on every joint; shoulder width 0.15–0.60 m (upstream),
  hip width 0.10–0.40 m (provisional; sample p1–p99 0.18–0.24 m); head projection
  ≥ 2 cm. Unknown uncertainty never passes (AGENTS.md rule 6).
- `resolved` requires ≥ 2 mutually consistent signals; any pair > 90° apart is a
  `conflict`; one signal is `ambiguous`; no torso signal is `unavailable`. Only
  `resolved` yields `facing_deg`. Reasons are always reported.
- Torso facing = circular mean of the chirality signals; the head is a sign check and
  is also reported as signed `head_torso_delta_deg`.
- `orientation_confidence` = 100 × mean resultant length of the agreeing unit vectors.
  It is project-derived agreement, not a probability.
- **Ball position and movement direction are never inputs.** The DRS scores alignment
  to the ball and research features compare facing with movement; using either to
  choose the sign would make them circular.

## Alternatives considered

- Keep velocity as a fallback (ADR-0002 step 2): rejected for the default resolver to
  keep facing–movement disagreement non-circular; may be tested as a separately named
  variant.
- Trust shoulder chirality alone (upstream example): rejected; a single label swap
  would go undetected.

## Consequences

- Coverage drops where only one signal passes the gates; facing is null there.
- A whole-body front/back confusion by the pose estimator flips all three signals
  together and cannot be detected from pose; agreement is internal consistency only.
- `orientation_to_ball_deg` is now null unless facing is resolved; a sign-free
  `axis_to_ball_deg` (0–90°) is exposed separately.

## Evidence

`tests/test_orientation.py`; sample agreement statistics above. Full-match coverage
and stability (EXP-002/003) are pending the body-pose archives.

## Competition impact

None; uses only SkillCorner pose joints.
