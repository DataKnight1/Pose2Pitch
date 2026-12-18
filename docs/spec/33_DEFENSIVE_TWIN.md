# Defensive Twin analytical workspace

The primary research question is whether posture improves one-second movement
prediction at the start of on-ball defensive engagements. The workspace also
supports anatomical inspection, directional reachability, experimental spatial
control, estimated visual access, and tactical interaction analysis throughout
both configured SkillCorner matches.

## Snapshot contract

`GET /api/matches/{match_id}/defensive-twin` accepts required `period` and
`timestamp_ms` in the provider match clock, optional `player_id`, optional
`target_player_id`, `horizon_ms` in 300, 500, 1000, 1500 or 2000, and a
pitch-grid resolution `cell_m` between 2 and 8. The response exposes
`schema_version`, `metric_version`, `status`, the requested and actual time,
`clock_ms`, periods, match metadata, tracking actors and ball, selected player,
`pose`, `readiness`, `spatial`, `vision`, `tactical`, and `observed_movement`.
Unavailable fields carry null or an explicit reason. A position is tagged with
its source detection state. Bounded snapshots use the latest tracking sample
at or before the request, at most 99 ms old, inside the requested period.
Provider IDs and period boundaries are preserved.

- The causal tracking window reads 10 Hz player positions. Velocity is the
  five-sample least-squares slope. Acceleration is the difference of two causal
  velocities 0.4 s apart divided by 0.4 s. Extrapolated tracking remains visible
  and is identified separately from detected tracking.
- Pose is read from measured `pose_skeletons.joints_json` at 25 Hz. The current
  sample is the latest source observation at or before the tracking frame and
  at most 39 ms old. Duplicate keys resolve by source frame order. A null sample
  stays unavailable. Feature history uses native samples in the same period,
  retaining gaps and joint error. The skeleton is shown in body-relative
  coordinates with the original joint errors available to inspect.
  Head rotation and historical accessibility use the selected threat's causal
  tracking geometry and earlier detected blockers. Historical orientation is
  unavailable where head quality fails.
- Observed movement is a separate outcome overlay. It uses a detected 10 Hz
  sample exactly one horizon after the anchor in the same period. It never feeds
  posture, readiness, arrival, visibility, or a spatial-control model.
- `GET /api/matches/{match_id}/defensive-twin/episodes` lists provider-tagged
  engagements, off-ball runs, and defensive phases, with source identity,
  subtype, period, anchor and end clocks, participants and outcomes where
  present. Phase rows carry their original `phase_index`, with no event ID.
  A match, period, and clock are enough to open an arbitrary tracking moment.
  With `anatomy=true`, the episode list keeps on-ball engagement anchors
  with recorded tracking and measured pose sufficient for contextual
  readiness under the existing joint-quality and facing rules.

Anatomy keeps the current sample when measured pose and contextual readiness
are available. Otherwise it selects an eligible engagement, prioritizing the
requested period and defender before time distance. Browse, playback and step
controls in Anatomy use the eligible engagements. Other views keep their
regular episode lists and time controls.

## Metric policy

**Biomechanics and readiness.** The versioned biomechanics profile includes
source-joint dependencies, feature-level quality, and sensitivity to positional
uncertainty. Angles use the conventions of spec 08. Pelvis height is a relative
vertical difference inside a body. Temporal differences use causal sequences.
The descriptive, contextual and directional DRI components use documented
posture transforms. Their weights and target relationships are hypotheses.
DRI output preserves component scores, unavailable reasons and quality.
Any empirical DRI model identifies its target and training split separately.
It is offered on eligible engagement anchors using the opposite match's fitted
parameters and the study's 0.5 s acceleration lag with complete detected
velocity windows. The readiness timeline scores historical samples relative
to the currently selected target direction.

**Spatial intelligence.** The comparison holds the roster and grid fixed.
The baseline progresses from position at rest through velocity and bounded
acceleration during reaction. The pose variant uses resolved facing, a cosine
turn cost and directional capacity, with directional readiness as an optional
capacity input. A player's pose surface stays unavailable when their heading
is unresolved. The collective hybrid uses the acceleration-conditioned XY
baseline for uncovered players and reports their count. When all players lack
eligible pose, the pose comparison is unavailable. Horizon-specific
time-decayed influence is a model score. Team shares and their differential
are expressed in score points. Arrivals and differentials use seconds,
reachability zones use metres, and a heading sensitivity envelope is a model
scenario. Ball-control probabilities require separate outcome calibration.

**Visual intelligence.** A speed-conditioned head-direction field and geometric
occlusion support ball, teammate, opponent and spatial accessibility. Head
uncertainty spreads the field; missing head measurements remain unavailable.
Combined influence uses a separate experimental visual-access adjustment.
The model estimates geometric access and cannot establish eye gaze or perception.
Methodological reference: [Bekkers et al.](https://arxiv.org/abs/2602.18519).

**Tactical context.** The selected player's team is the reference team. The
explicitly selected target, current opponent in possession, or nearest
opponent (in that order) defines the primary interaction. The response names
the selection rule. A cover point is two metres toward the selected defender's
own goal from the target. Team width, depth, partnerships and exposure are
derived from the tracking frame; they describe shape, with no inferred tactical
assignment. Episode outcomes are provider fields and are separate from model
predictions.

The Defensive unit view supports the defender's half and its three equal-width
touchline-to-touchline channels. Each region uses the same fixed pitch grid and
reports the number of supported cells, mean control-score differential, and
tracking and pose-hybrid areas for cells above half of the modeled influence.
Coordinates are in the tracking pitch frame.

## Rendering and storage

Compute the bounded grid on demand from the read-only DuckDB store. Preserve
model versions and quality in the payload. The workspace carries match, period,
time, player and original episode across Studio, Twin, Lab and Data Explorer.
Render one spatial layer at a time, expose its scale and provenance, and keep
an accessible numeric readout. A 2D anatomical view remains usable when WebGL
is unavailable. Motion follows the global reduced-motion setting.

Research records use spec 11. Held-out comparisons on the two known matches
are exploratory follow-ups. Independently unavailable outcomes stay explicitly
unavailable. The experiment record, release tests and user-facing interpretation
each document their own evidence.

- [Engagement movement and empirical readiness](../../experiments/exp_20261207_defensive_twin_v01/README.md)
  evaluates the six input groups, secondary movement and event outcomes, and
  the directional readiness fit.
- [Directional reachability and visual containment](../../experiments/exp_20261207_pad_pc_reachability_v01/README.md)
  evaluates observed endpoint coverage across the five horizons and tests the
  incremental visual-access feature on observed containment. Team control and
  lane overlays stay hypothesis-driven.
