# Definitions and Nomenclature

## Observed

Value directly present in an allowed source file at the relevant timestamp/frame.

## Interpolated

Value calculated between source observations, e.g. 10 Hz XY resampled to the 25 Hz pose clock. Must be flagged.

## Extrapolated

SkillCorner/source state where a player location exists even though not currently detected, or a project-derived extrapolation if ever introduced. Preserve source meaning separately from project transformations.

## Derived

Calculated deterministically from allowed source data, e.g. distance to ball or joint angle.

## Modelled / estimated

Requires a model or heuristic assumptions, e.g. pitch-control surface or composite DRS. Label explicitly.

## Pose present

The player's `joints` field is available for the frame. This does not automatically mean the pose passes project quality gates.

## Pose quality

Project-derived measure summarizing joint availability and SkillCorner-predicted error for the feature being computed.

## Body facing

Estimated forward direction of the player's torso in pitch XY coordinates after resolving the perpendicular-axis sign ambiguity. Can be unknown.

## Orientation error

Smallest angular difference between body facing and a target bearing.

## Defensive stance

A descriptive pose/movement state based on stance width, lower-body angles and trunk geometry. Not a medical assessment.

## Defensive readiness

Project-defined football-analytics concept representing how well a player is positionally, directionally and physically prepared to respond to a relevant threat at a moment.

## DRS-core

Defensive Readiness Score using tracking and pose-derived components only.

## DRS-context

Variant incorporating contextual/event features. Must not be used in a leaky evaluation against the same contextual target.

## Relevant attacker

The opponent selected by an explicit, stored rule for a defender/time, such as current ball carrier or nearest opponent when ball-carrier identity is unavailable.

## Digital twin

A synthetic reconstruction generated from the competition data. It is not original broadcast video and does not claim to replicate the broadcast camera exactly.

## Headline metric

A metric shown prominently in the dashboard or submission. Headline metrics require versioning, quality policy, tests and experiment evidence.
