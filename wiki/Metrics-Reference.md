# Metrics reference

Every derived and analytical metric Pose2Pitch computes, in one place: what it measures,
its version string exactly as it appears in the code, its lineage label, the field that
carries its quality or confidence, and its status. The one-line definitions are
summaries; the linked specifications are normative. Results are in
[Research and results](Research-and-Results) and [Experiments](Experiments), the stored
columns in [Data dictionary](Data-Dictionary), the endpoints in
[API reference](API-Reference), and short definitions in the [Glossary](Glossary).

## What counts as a metric

A metric here is a value the project computes from the SkillCorner data rather than
copies from it: joint geometry, causal velocities, model outputs such as arrival times,
and composite scores. Each one is deterministic, versioned (`metric_version`),
documented, and carries a quality or confidence field where relevant
([AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md) §2.6). Values
copied from the files (`SOURCE`) or only normalized in type, unit or time (`NORMALIZED`)
are described in [Data and lineage](Data-and-Lineage).

Metrics carry one of the two remaining labels:

- `DERIVED`: a deterministic derived feature;
- `EXPERIMENTAL`: an unvalidated research metric or heuristic.

What the documents say about pose metrics:

- the [README](https://github.com/DataKnight1/Pose2Pitch/blob/main/README.md): "every
  pose metric stays EXPERIMENTAL, and nothing is causal, medical or a measure of
  perception";
- [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md):
  all reachability and awareness metrics are EXPERIMENTAL, and "none is scientifically
  validated";
- [spec 06](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md)
  labels the stored pose-feature table "DERIVED / EXPERIMENTAL (facing)".

So `DERIVED` on a pose row below means deterministic geometry, not validated. In the
Status column, `tested` means the software tests pass; it never implies scientific
validity (AGENTS.md §3.5).

## Pose and body

Rows of the `pose_features_25hz` derived table carry `metric_version` `pose_features_v1`;
the `facing_v2` and `pose_quality_v1` versions are recorded with the table's parameters in
the `derived_tables` catalog (spec 06,
[ADR-0007](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0007-versioned-derived-tables.md)).
A value is null when the joints it needs fail the quality gates; nothing is defaulted or
interpolated.

| Metric | Version | Lineage | What it measures | Quality or confidence field | Status | Spec |
|---|---|---|---|---|---|---|
| Skeleton quality | `pose_quality_v1` | DERIVED | Whether each skeleton's joints are valid, have a known `p90_mae_cm` within the gate (default 15 cm) and plausible segment lengths, without changing the source joints. | `quality_flags`, `usable_torso`, `usable_head`, `usable_lower_body`, `median_error_cm`, `worst_core_error_cm` | tested; thresholds are provisional defaults | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) §13, [spec 06](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md) |
| Torso facing (`torso_facing_deg`) | `facing_v2` | EXPERIMENTAL | The torso's forward direction in the pitch frame (0° = +x, counter-clockwise), given only when the 180° ambiguity is resolved. | `facing_status` (`resolved`, `ambiguous`, `conflict`, `unavailable`), `orientation_confidence`, `n_agreeing_signals`, `reasons` | tested; ADR accepted, thresholds provisional | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md), [ADR-0005](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0005-chirality-consensus-facing.md) |
| Orientation confidence (`orientation_confidence`) | `facing_v2` | EXPERIMENTAL | 100 × the mean resultant length of the agreeing facing signals: the internal agreement of one estimator, not a probability. | null unless facing is resolved | tested | [ADR-0005](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0005-chirality-consensus-facing.md) |
| Body axis (`body_axis_deg`) | `facing_v2` | EXPERIMENTAL | The lateral body axis folded to [0, 180), with no front/back sign. | needs at least one torso signal | tested | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) |
| Head–torso delta (`head_torso_delta_deg`) | `facing_v2` | EXPERIMENTAL | Signed angle of the label-free head direction relative to torso facing, in [−180, 180). | null unless facing is resolved; `head_method` | tested | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) |
| Head–torso decoupling (HTD) | `tactical_metrics_v1` | EXPERIMENTAL | The absolute head–torso angle, `\|wrap(head − torso)\|` in [0, 180]. | null unless facing is resolved | tested; no empirical claim | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Trunk twist (`shoulder_hip_delta_deg`) | `pose_features_v1` | DERIVED | Signed hip chirality minus shoulder chirality. | null unless both chirality signals pass the facing gates | tested | [spec 06](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md) |
| Knee flexion (`left_knee_flexion_deg`, `right_knee_flexion_deg`) | `pose_features_v1` | DERIVED | 180° minus the 3D hip–knee–ankle angle (0 = straight leg): a geometric proxy, not a clinical measure. | `usable_lower_body` | tested | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) §7 |
| Stance width (`stance_width_m`) | `pose_features_v1` | DERIVED | XY distance between the ankles; `stance_width_norm` divides it by a player-local leg length when one is supplied and is not stored. | null unless both ankles pass the gates | tested | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) §9 |
| Trunk lean (`trunk_lean_deg`) | `pose_features_v1` | DERIVED | Angle of the neck − midHip vector from the body vertical (pose z is used only within the body). | null unless neck and midHip pass the `p90_mae_cm` gate | tested | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) §10 |
| Movement–facing offset and mode (`movement_facing_offset_deg`, `movement_mode`) | `pose_features_v1` | EXPERIMENTAL | Angle between the causal movement bearing and torso facing, classed `forward` (< 45°), `lateral` or `backward` (> 135°); computed where tracking is joined (`app/anchors.py`), not stored in `pose_features_25hz`. | null below 1 m/s or without resolved facing | tested | [`pose_features.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/pose_features.py), [ADR-0007](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0007-versioned-derived-tables.md) |

### Legacy per-frame pose metrics (`pose_metrics`)

The `pose_metrics` table predates the versioned derived tables and has no
`metric_version` column. Its definitions are unchanged
([spec 30](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/30_TEAM_POSE_PLAYBACK.md)),
and it feeds the DRS stance component, the player timeline and the physical demand
review. Its values are null only when a joint is missing; they apply no `p90_mae_cm`
gate.

| Metric | Version | Lineage | What it measures | Quality or confidence field | Status | Spec |
|---|---|---|---|---|---|---|
| Body axis (`body_axis_deg`) | none | DERIVED | Circular mean of the hip and shoulder axes in [0, 180); the 180° ambiguity is not resolved. | none | legacy, unchanged | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) |
| Knee angle (`left_knee_deg`, `right_knee_deg`) | none | DERIVED | The 3D hip–knee–ankle angle itself (180° = straight leg), unlike the flexion above. | none | legacy, unchanged | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) §7 |
| Hip angle (`left_hip_deg`, `right_hip_deg`) | definition id `shoulder_hip_knee_angle_v0` | DERIVED | The shoulder–hip–knee angle. | none | legacy, unchanged | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) |
| Trunk lean and stance width (`trunk_lean_deg`, `stance_width_m`) | none | DERIVED | Trunk lean from the vertical and XY ankle distance, computed without quality gates. | none | legacy, unchanged | [spec 08](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/08_POSE_ANALYTICS.md) |
| Pose error and confidence (`avg_error_cm`, `pose_confidence`) | none | DERIVED | Mean `p90_mae_cm` over nine shoulder, hip, knee and ankle joints (midHip included), and a 0–100 confidence mapped from it; project-derived, not a SkillCorner probability. | is itself the confidence | legacy, unchanged | [spec 22](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/22_UI_DATA_LINEAGE.md) |

## Movement and reachability

| Metric | Version | Lineage | What it measures | Quality or confidence field | Status | Spec |
|---|---|---|---|---|---|---|
| Causal velocity (`vx_mps`, `vy_mps`, `speed_mps`) | `kinematics_v1` | DERIVED | Least-squares slope of 10 Hz tracking positions over [t − 0.4 s, t], from past samples only. | null unless the window is complete (5 samples, 400 ms); `velocity_window_detected` | tested | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md), [spec 06](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md) |
| XY arrival time `T_xy(x)` and reachable disk | `reach_xy_v1` | EXPERIMENTAL | Time to reach a point under a drag motion model after a 0.2 s reaction delay; the reachable set at a horizon is a disk. | needs a complete velocity window (`incomplete_velocity_window`); calibrated horizon 1 s | internally validated as a coverage model at 1 s ([XY baseline v02](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_reachability_xy_baseline_v02/README.md)); labelled modelled (EXPERIMENTAL) in spec 22 | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Pose arrival time `T_pose(x)` | `reach_pose_v1` | EXPERIMENTAL | `T_xy` plus a turn cost that grows with the angle between torso facing and the target direction (`additive_turn`), or speed and acceleration scaled by that angle (`directional_capacity`). | needs resolved facing (`pose_missing`, `facing_unresolved`); `calibrated: false` | evaluated: pre-registered S3 not met, turn parameters unstable across folds ([pose ablation](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pose_reachability_ablation_v01/README.md)) | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Pose-adjusted arrival advantage (PAAA) | `tactical_metrics_v1` | EXPERIMENTAL | How body orientation changes who reaches a point first: `T_def,pose − T_att,pose` in seconds (> 0 favours the attacker), reported with the XY counterpart. | `status`; unavailable unless both facings are resolved | tested (definitions and unit tests); not evaluated as a metric | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Cover point | `tactical_metrics_v1` | DERIVED | The goal-side point 2 m from the attacker towards the defended goal. | uses the period-specific defended goal | tested | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md), [spec 22](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/22_UI_DATA_LINEAGE.md) |
| Defensive recovery debt (DRD) | `tactical_metrics_v1` | EXPERIMENTAL | Extra estimated time to reach the cover point attributable to body orientation: `T_pose,d(c) − T_xy,d(c)` in seconds. | `status`; unavailable without resolved facing | tested (definitions and unit tests); not evaluated as a metric | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Movement preparation lead time (MPLT) | `tactical_metrics_v1` | EXPERIMENTAL | How long before a turn (> 45° within 0.6 s at ≥ 2 m/s) resolved facing already stayed within 30° of the new heading; descriptive timing, not intent. | `status` `no_prior_alignment`; a gap > 120 ms in resolved facing breaks the run | tested (definitions and unit tests); not evaluated as a metric | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |

## Passing, space and awareness

| Metric | Version | Lineage | What it measures | Quality or confidence field | Status | Spec |
|---|---|---|---|---|---|---|
| Contest and accessible space | `interception_v1` | EXPERIMENTAL | Which team reaches a point or pitch cell first relative to the ball, `T_def − max(T_att, T_ball)`, with the ball moving straight at constant speed; summed into attack, defence and contested areas. | `status` (`attack_advantage`, `defense_advantage`, `contested`, `unavailable`); counts of players without a usable state | tested | [`interception.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/interception.py), [spec 23](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/23_API_CONTRACT.md) (`/space`) |
| Visual access (`p_visible`) | `visual_access_v1` | EXPERIMENTAL | An estimate of whether a bearing lies inside the field of view of the head direction, `p_fov × (1 − occlusion)`; not observed gaze, attention or perception. | `spread_deg` from the head joints' `p90_mae_cm`; unavailable `pose_missing`, `head_unavailable` | tested; perceptual validity cannot be verified with permitted data | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Passing options | `opportunities_v1` | EXPERIMENTAL | Every teammate as an option at decision time, from the tracking state only: line margin, receiver advantage, feasibility and a geometric value gain (not a threat model). | `feasible` is null when a margin cannot be computed | tested; XY choice model evaluated ([pass choice](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pass_choice_xy_v01/README.md)) | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Actionable opportunity exposure (AOE) | `opportunities_v1` | EXPERIMENTAL | `Σ value_gain · p_visible` over the feasible options. | `status`; unavailable without visual access | tested; no empirical claim | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Opportunity awareness gap (OAG) | `opportunities_v1` | EXPERIMENTAL | `Σ value_gain · (1 − p_visible)` over the feasible options; an option outside the estimated field of view is not a confirmed missed opportunity. | `status`; unavailable without visual access | tested; no empirical claim | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Pre-reception information timing (PRIT) | `opportunities_v1` | EXPERIMENTAL | Seconds between the last sample with `p_visible ≥ 0.5` and the reception. | null if never visible or if a gap > 200 ms breaks the evidence | tested; no empirical claim | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Valued space capture (VSC) | `tactical_metrics_v1` | EXPERIMENTAL | Value-weighted area the attacking team controls where this player is its earliest arrival (XY model by default). | `status` | tested (definitions and unit tests); not evaluated as a metric | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Space denial contribution (SDC) | `tactical_metrics_v1` | EXPERIMENTAL | Change in the attacking team's valued accessible space when the defender is removed from the model: a model counterfactual, not a causal effect. | `status` | tested (definitions and unit tests); not evaluated as a metric | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Awareness-to-action conversion (AAC) | `tactical_metrics_v1` | EXPERIMENTAL | Per decision, whether the chosen option was feasible and estimated visible, and its rank by `p_visible`; aggregates are associations, not effects. | `status`; unavailable without visual access | tested; no empirical claim | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) |
| Pose arm of pass choice (`p_visible`, `angle_from_head` per option) | `choice_pose_v1` | EXPERIMENTAL | The carrier's head from the nearest 25 Hz observation within ±20 ms of the decision frame, added to the XY conditional-logit pass-target model. | a decision without a usable head is ineligible; the head is never imputed | evaluated: pre-registered criterion met, exploratory analysis shows a late cue; awareness not validated | [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md), [pass choice](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pass_choice_xy_v01/README.md) |

## Defensive Readiness Score

Computed per request on the player snapshot (not materialized). The snapshot reports
`metric_versions` with `facing_v2` and `drs_v0_3`.

| Metric | Version | Lineage | What it measures | Quality or confidence field | Status | Spec |
|---|---|---|---|---|---|---|
| DRS-core (`score`) | `drs_v0_3` (`drs_v0_3-core`) | EXPERIMENTAL | Weighted sum of the four components below with the spec 09 seed weights. | `quality` (`orientation_confidence`, `pose_confidence`, `facing_status`), never weighted in; null if a component is missing | no empirical evaluation yet | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md), [ADR-0003](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0003-drs-core-separation.md) |
| DRS partial score (`partial_score`) | `drs_v0_3` | EXPERIMENTAL | Weighted mean over the available components with re-normalized weights, returned only under this name. | `missing_components` | no empirical evaluation yet | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §8 |
| DRS-context (`drs_context`) | `drs_v0_3` (`drs_v0_3-context`) | EXPERIMENTAL | DRS-core plus an event-pressure component, computed only when event pressure is supplied. | as DRS-core | defined; the player snapshot supplies no event pressure, so its `drs_context` is null | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md), [ADR-0003](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0003-drs-core-separation.md) |
| Positioning component (`positioning`) | `drs_v0_3` | EXPERIMENTAL | A 0–100 score of the distances to the ball and to the nearest opponent against target distances. | null when both distances are missing | no empirical evaluation yet | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §3 |
| Orientation component (`body_orientation`) | `drs_v0_3` | EXPERIMENTAL | A 0–100 score of the alignment between resolved facing and the ball bearing: 100 when facing the ball, 0 at 90° or more. | null unless facing is resolved | no empirical evaluation yet | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §4 |
| Stance component (`stance`; timeline `stance_score`, alias `readiness`) | `drs_v0_3` | EXPERIMENTAL | A 0–100 score of the legacy knee angles and stance width against target values. | `pose_confidence`, reported beside it | no empirical evaluation yet | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §5 |
| Movement-readiness component (`movement_readiness`) | `drs_v0_3` | EXPERIMENTAL | A 0–100 score of the player's speed against a target speed. | null without a velocity | no empirical evaluation yet | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §6 |
| Orientation to ball, attacker and goal (`orientation_to_ball_deg`, `orientation_to_attacker_deg`, `orientation_to_goal_deg`) | none of its own | DERIVED | Absolute angle in [0, 180] between resolved facing and the bearing to the ball, the relevant attacker or the own goal. | null unless facing is resolved; a sign-free `axis_to_ball_deg` (0–90°) is given separately | unit-tested | [spec 22](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/22_UI_DATA_LINEAGE.md), [ADR-0005](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0005-chirality-consensus-facing.md) |
| Goal-side indicator (`goal_side`) | none of its own | DERIVED | How far the defender projects between the relevant attacker and the own goal (`projection_distance_m`, `lateral_deviation_m`, `goal_side_ratio`), plus the `is_goal_side` flag. | `relevant_attacker_rule` (`possession_player` or `nearest_opponent`) | unit-tested | [spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §1–2 |

## Physical demand review

A whole-match review layer for clip triage, not an injury prediction model
([spec 28](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/28_DEMO_PERFORMANCE_RISK_MODEL.md)).
The response carries `metric_version` `demo_physical_risk_v0_1`.

| Metric | Version | Lineage | What it measures | Quality or confidence field | Status | Spec |
|---|---|---|---|---|---|---|
| Physical load (`distance_m`, `high_intensity_distance_m`, `sprint_distance_m`, counts, `max_speed_mps`, `psv99_mps`, acceleration counts, per-90 values) | `demo_physical_risk_v0_1` | DERIVED | Tracking load from adjacent valid steps (0.05–0.25 s apart, 0–12 m/s), with high intensity at ≥ 5.5 m/s and sprints at ≥ 7.0 m/s. | `tracking_detection_rate` | demo review layer | [spec 28](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/28_DEMO_PERFORMANCE_RISK_MODEL.md) |
| Pose summary (`pose_coverage_pct`, `avg_pose_confidence`, `avg_pose_error_cm`, `p90_pose_error_cm`, trunk lean, stance width, knee angle) | `demo_physical_risk_v0_1` | DERIVED | Summaries of observed pose rows; coverage is measured against the expected 25 Hz coverage over the player's valid tracking time. | missing pose stays missing | demo review layer | [spec 28](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/28_DEMO_PERFORMANCE_RISK_MODEL.md) |
| Demo monitoring score (`demo_risk_score`) | `demo_physical_risk_v0_1` | EXPERIMENTAL | A triage score from within-match percentiles of distance, high-intensity distance, sprints, acceleration and deceleration, and a posture proxy; missing components are dropped and weights re-normalized. | null under 15 valid tracking minutes (`SMALL_SAMPLE`); `LOW_POSE_COVERAGE` and `LOW_POSE_CONFIDENCE` flags | demo only; flags are review prompts, not medical findings | [spec 28](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/28_DEMO_PERFORMANCE_RISK_MODEL.md) |

## Other versioned definitions

These are not metrics, but they carry version strings that appear next to metric
results.

| Version | What it is | Spec |
|---|---|---|
| `event_windows_v1` | Deterministic windows around Dynamic Events (`event_window` table); never cross a period | [spec 06](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md) |
| `anchors_v1` | Leakage-controlled player anchors for the movement experiments | [`anchors.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/anchors.py) |
| `decisions_v1` | Pass decisions with outcome-independent choice sets | [`decisions.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/decisions.py) |
| `frame_state_v1` | Period-aware snapshot of one tracking frame for the analytical endpoints | [`frame_state.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/frame_state.py) |
| `evaluation_v1`, `ablation_v1` | Grouped splits, block bootstrap and the pose-vs-XY ablation analyses | [`evaluation.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/evaluation.py), [`ablation.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/ablation.py) |
| `case_rule_v1` | The pre-declared rule for which engagements may be shown as case studies | [spec 27](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/27_ANALYTICAL_REPORTING.md) |
| `post_match_report_v1` | The post-match report | [spec 27](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/27_ANALYTICAL_REPORTING.md) |
| `episode_v1`, `episode_list_v1` | Match Studio episode bundles and the episode list | [spec 32](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md) |
| `insights_v1` (rule `insight_rule_v2`) | Insight cards and the rule that curates them | [spec 32](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md) |
| `source_contract_v1` | Validators for every SkillCorner source family | [`contracts.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/contracts.py) |
| `derived_v1`, `store_contract_v2` | Derived-table schema version and the pipeline version on every derived row | [ADR-0007](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0007-versioned-derived-tables.md) |

## Facing and the 180° ambiguity

A shoulder or hip line gives the body's lateral axis. Forward is perpendicular to it, so
the axis alone could point either way (AGENTS.md §2.5). `facing_v2`
([ADR-0005](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0005-chirality-consensus-facing.md))
resolves the sign only when independent signals agree:

- **Signals.** Shoulder chirality and hip chirality (SkillCorner labels joints left and
  right; forward is the left→right axis rotated by +90°), and a label-free head direction
  (nose minus the ear midpoint, falling back to nose minus neck). XY only, because pose z
  is relative.
- **Gates.** Each signal needs both joints present, a known `p90_mae_cm` of at most
  15 cm on every joint, and a plausible width (shoulders 0.15–0.60 m, hips
  0.10–0.40 m) or head projection (at least 2 cm). Unknown uncertainty never passes.
- **Decision.** `resolved` needs at least two mutually consistent signals. Any pair more
  than 90° apart is a `conflict`, a single signal is `ambiguous`, and no torso signal is
  `unavailable`. Only `resolved` gives a facing angle, and the reasons are always
  reported.
- **Never inputs.** Ball position and movement direction are not used to choose the sign:
  DRS scores alignment to the ball and the research compares facing with movement, so
  either would make those quantities circular. The v0.1 resolver could fall back to the
  candidate pointing at the ball; facing_v2 replaced it.
- **Limits.** A whole-body front/back confusion by the pose estimator flips all three
  signals together and cannot be detected from pose. Agreement is internal consistency
  only, and the thresholds are provisional.

Unresolved facing stays unresolved. Torso facing is then null, every pose-conditioned
metric returns `status: unavailable` with a reason, and none falls back silently to the
XY model (spec 31). The sign-free `body_axis_deg` and `axis_to_ball_deg` remain
available. Coverage of resolved facing must be reported next to any aggregate; the
measured coverage is in [Research and results](Research-and-Results).

## DRS v0.3

The Defensive Readiness Score is a project-defined, EXPERIMENTAL heuristic, not an
industry ground truth (spec 27). Version `drs_v0_3` (2026-10-10) changed v0.1 and v0.2,
which broke the confidence rule of
[spec 09](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/09_DEFENSIVE_METRICS.md) §8:

- **Confidence is reported, not weighted in.** `pose_confidence` is no longer a weighted
  component. Confidence is returned in `quality` (`orientation_confidence`,
  `pose_confidence`, `facing_status`), because multiplying the score by confidence would
  change what it means.
- **Null when a component is missing.** If any core component is null, `score` is null. A
  re-normalized value is returned only as `partial_score`, together with
  `missing_components`. The score is never silently reweighted.
- **Seed weights.** Core: positioning 0.30, orientation 0.35, stance 0.15, movement
  0.20 (the spec 09 §7 experiment seed). Context: 0.25, 0.30, 0.10, 0.15 and event
  pressure 0.20. Neither set is validated.
- **Resolved facing only.** The orientation component is the alignment of the resolved
  facing with the ball bearing, and it is null when facing is not resolved.
- **Period-aware goals.** Own goal, goal-side geometry and goal bearings use the
  period-specific attacking direction from `home_team_side`.
- **Timeline.** The player timeline's `readiness` is the stance component only (alias
  `stance_score`); confidence is plotted separately.
- **Core and context.** DRS-core uses tracking and pose only. DRS-context adds event
  pressure and must not be evaluated against outcomes that reuse the same SkillCorner
  pressure ([ADR-0003](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0003-drs-core-separation.md)).

Spec 09 records that no empirical evaluation of DRS exists yet: the DRS experiments
EXP-004, EXP-005 and EXP-006 are pending.

## How versions change

- **Every metric is versioned.** Each derived metric is deterministic, versioned,
  documented and carries a quality or confidence field where relevant; derived values
  never overwrite source columns (AGENTS.md §2.6).
- **What forces a new version.** A changed formula, changed weights, a materially changed
  quality threshold, a changed target or relevant-attacker policy, or smoothing that
  materially changes a feature's meaning. Pure UI formatting does not (spec 09 §11).
- **A formula change needs a new version and evidence.** Metric changes carry a new
  version and experiment evidence (AGENTS.md §8). The specification in `docs/spec/` and
  the tests change in the same change, and an ADR is recorded when metric semantics or
  score weights change (AGENTS.md §4.4).
- **Never as a side effect.** Metric formulas, hypotheses, outcomes and criteria are not
  changed as a side effect of other work (AGENTS.md §3.6). A new confirmatory test is a
  new, pre-registered experiment version (`exp_YYYYMMDD_<slug>_vNN`, AGENTS.md §3.1).
- **Versions coexist.** In the store a changed definition must bump the version; versions
  are never overwritten by one another, and rebuilding a table from changed inputs under
  the same version fails with `VersionConflict` unless `--replace` is given (ADR-0007).
  `GET /api/provenance` lists the versions in use.
- **Leaving EXPERIMENTAL.** A metric leaves EXPERIMENTAL status only after its
  pre-registered experiment shows held-out improvement over its baseline on both matches,
  its limitations are documented and an ADR records the decision (spec 31; promotion
  protocol in
  [spec 11](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/11_EXPERIMENT_STORE.md)).
  No ADR records a promotion yet.
- **Rules too.** A changed case-study rule needs a new version
  ([spec 27](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/27_ANALYTICAL_REPORTING.md)).
