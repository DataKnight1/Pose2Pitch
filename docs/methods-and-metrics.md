# Methods and metrics

Every derived value the app shows, with its version string as it appears in the code, its lineage label and the field that carries its quality or confidence. A metric here is computed from the SkillCorner data, not copied from it. Each is deterministic and versioned, and derived values never overwrite source columns.

**Labels.** `SOURCE` is copied from SkillCorner, `NORMALIZED` changes only type, unit or time, `DERIVED` is a deterministic derived feature, and `EXPERIMENTAL` is an unvalidated research metric or heuristic. `DERIVED` on a pose metric means deterministic geometry, not validated. The word *tested* in this project means the software tests pass; it never implies scientific validity.

**Evidence levels** shown on the model cards: *empirically supported* (checked against held-out data), *partly supported*, *descriptive* (counts or shapes with no predictive claim), *provider value* (SkillCorner's own model) and *not validated*. [Research](research.md) holds the checks.

## Match-page layers

All layers use only the two configured matches. The pitch grid is 21 columns by 14 rows (5 m by 4.86 m on a 105 by 68 m pitch), listed row by row from the lowest y; it is symmetric, so reversing the list turns the attack around.

| Version | Shows | Lineage | Quality or limit |
|---|---|---|---|
| `threat_surface_v1` | Mean SkillCorner threat offered in each square | DERIVED from SOURCE `xthreat` | A square with kernel weight under 4 is null and stays empty |
| `pass_threat_v2` | Each pass as an arc coloured by SkillCorner's threat of the pass | SOURCE | The provider's value; its method is not published in the data |
| `pitch_control_v1` | Which team reaches each square first | EXPERIMENTAL | Fixed parameters; percentages are not calibrated probabilities |
| `reach_xy_v1` (display) | Where the selected player can be one second from now | DERIVED, calibrated | Needs a complete causal velocity window |
| `body_load_v1` | Potential-risk actions and the limb that carries them | EXPERIMENTAL | Not validated; see below |
| `live_match_v1` | Running score, shots, passes, threat, duels, distance and possession | SOURCE counts, DERIVED possession and distance | Counts only events before the playhead |
| `duel_clusters_v1` | Groups of similar defensive duels | DERIVED, descriptive | Outcome is never a feature |

**Threat surface.** SkillCorner attaches an expected-threat value (`xthreat`) to every passing option. The surface places each option where its player stood at the peak passing-option frame, turns the attack left to right, and takes a Gaussian-weighted mean per square (kernel standard deviation 4 m; both matches pooled, 5,359 options; mirrored across the long axis). The highest square is 0.111. It describes the options that occurred in two matches, so it is not a complete expected-threat model. On the pitch, the experimental display uses the square root of (oriented threat x the possession side's control fraction / surface maximum) for colour and height. This displays reachable passing threat; it is not a new estimate of goal probability.

**Pitch control.** The arrival time of every tracked player at every square comes from `reach_xy_v1`, with the team in possession limited by the flight time of the ball. The two best times go through the `interception_v1` logistic. Values are whole percentages for the team in possession, at a 400 ms step by default (a request covers at most 20 s). A sample with no team in possession, no tracked ball or no known attack direction has a null grid. A square nobody reaches within 6 s keeps 50 % in the model and is marked unreachable on the display. The browser blends two samples of one possession for display but never across a possession change or a gap longer than 800 ms.

**Pass arcs.** Dynamic Events gives positions as if the team attacked left to right; `pass_threat_v2` turns them back with the row's `attacking_side`. The arc grows from the passer at a typical pass speed (16 m/s, drawn for 0.35 to 1.6 s). Colour goes from pale to yellow to red with the square root of the threat, capped at 0.2. A completed pass is labelled with its threat; a lost pass is grey and labelled `Pass lost`.

**One-second reach display.** `reach_xy_v1` with calibrated parameters from `config/settings.json`: a disk under the player for a one-second horizon. The browser computes velocity as the causal least-squares slope over the last 400 ms and draws nothing unless all five 10 Hz samples are present.

**Body load (`body_load_v1`, EXPERIMENTAL).** It marks actions that put a high demand on one part of the body:

| Action | Elevated | High | Limb |
|---|---|---|---|
| Hard braking | at least 3 m/s2 from at least 4 m/s | at least 4.5 m/s2, or knee flexion below 30 degrees | planted leg |
| Sharp cut | at least 3 m/s2 across the running direction, from at least 4 m/s | at least 4.5 m/s2, or knee flexion below 30 degrees | planted leg |
| Sprint | at least 7 m/s for 500 ms | at least 8 m/s | both thighs |
| Hand to ground | hand below 0.3 m with the hips below 0.6 m, for 160 ms | not used | that arm |

Acceleration is the change of the causal 10 Hz velocity over 400 ms, split along and across the running direction, and must last 200 ms. A change over 9 m/s2 or a speed over 11 m/s is treated as a tracking error and ignored; extrapolated positions are excluded and gaps are never bridged. The planted leg is the foot furthest against the acceleration, needs both feet at least 15 cm apart and joint errors inside the policy limits within 60 ms of the action; otherwise the side is unknown and both legs are marked. The colour stays for 900 ms after the action, for display only.

> **A coloured limb marks a potential-risk action, a moment worth reviewing. `body_load_v1` does not predict injury and gives no probability.** The data has no injury records, so nothing can be trained or tested against injuries and the flag has no known accuracy for that purpose. The thresholds are project settings, not medical limits; the kinds of action are motivated by published video studies of injuries, which do not supply the numbers. In the two matches it flags 1,206 and 1,534 actions.

**Live ledger.** Passes, shots and goals come from `player_possession` rows dated when the possession ends; threat of passes tried is the `xthreat` of the targeted option; defensive duels are `on_ball_engagement` rows; possession and distance are summed from 10 Hz samples in 5 s steps (speeds over 11 m/s are excluded from distance); high body load counts `body_load_v1` actions at the high level. Only goals that SkillCorner attaches to a shot are counted, and the totals equal the final scores of both matches.

**Similar duels (`duel_clusters_v1`).** Each on-ball engagement is described at its start by causal 10 Hz kinematics of the defender and the ball carrier: the carrier's position turned to attack towards +x, the distance from the long axis, the defender-carrier distance, the defender's speed, the closing speed and the carrier's speed. k-means (k-means++ start, seed 20261214, six groups) runs on the standardised features; each group gets a plain-words label from its centre and each duel its six closest duels. Duels without kinematics for both players are left out (4 of 930 and 5 of 1,025).

## Pose and body

Rows of `pose_features_25hz` carry `pose_features_v1`; `facing_v2` and `pose_quality_v1` are recorded in the catalogue. A value is null when the joints it needs fail the quality gates.

| Metric | Version | Lineage | Measures | Quality or confidence field |
|---|---|---|---|---|
| Skeleton quality | `pose_quality_v1` | DERIVED | Whether joints are valid, have a known `p90_mae_cm` within the gate (15 cm) and plausible segment lengths | `quality_flags`, `usable_torso`, `usable_head`, `usable_lower_body`, `median_error_cm` |
| Torso facing | `facing_v2` | EXPERIMENTAL | Forward direction of the torso in the pitch frame (0 degrees = +x, anticlockwise), only when the 180-degree ambiguity is resolved | `facing_status`, `orientation_confidence`, `n_agreeing_signals` |
| Orientation confidence | `facing_v2` | EXPERIMENTAL | 100 x the mean resultant length of the agreeing signals: internal agreement of one estimator, not a probability | null unless resolved |
| Body axis | `facing_v2` | EXPERIMENTAL | Lateral axis folded to 0 to 180 degrees, without a front or back sign | needs a torso signal |
| Head-torso delta | `facing_v2` | EXPERIMENTAL | Signed angle of the head direction relative to torso facing | null unless resolved |
| Trunk twist | `pose_features_v1` | DERIVED | Hip chirality minus shoulder chirality | both signals pass the gates |
| Knee flexion | `pose_features_v1` | DERIVED | 180 degrees minus the 3D hip-knee-ankle angle (0 = straight leg); a geometric proxy, not clinical | `usable_lower_body` |
| Stance width | `pose_features_v1` | DERIVED | XY distance between the ankles | both ankles pass the gates |
| Trunk lean | `pose_features_v1` | DERIVED | Angle of the neck-to-mid-hip vector from vertical | neck and mid-hip pass the gate |
| Biomechanics profile | `biomechanics_v1` | DERIVED | Quality-gated joint geometry and causal kinematics with sensitivity to positional uncertainty | per-feature quality |
| Pose error and confidence | none (legacy) | DERIVED | Mean `p90_mae_cm` of nine core joints and a 0 to 100 confidence derived from it; not a SkillCorner probability | is itself the confidence |
| Running posture | none | DERIVED | The most common paired 10-degree bands of trunk lean and knee bend while high-speed running and sprinting, with a measured example for each | coverage and confidence travel with it; examples need pose within 20 ms and confidence of at least 50 % |
| Movement-facing offset | `pose_features_v1` | EXPERIMENTAL | Angle between the causal movement bearing and torso facing, classed forward, lateral or backward | null below 1 m/s or without resolved facing |

### Defensive Readiness Score (`drs_v0_3`, EXPERIMENTAL)

A project-defined interpretable heuristic, not an industry ground truth or a coaching grade. The core is a weighted sum of four 0 to 100 components: positioning (distances to the ball and nearest opponent against targets, weight 0.30), orientation (alignment of resolved facing with the ball bearing: 100 facing the ball, 0 at 90 degrees or more, weight 0.35), stance (knee angles and stance width against targets, 0.15) and movement readiness (speed against a target, 0.20). The weights are seed values, not validated.

- Confidence (`orientation_confidence`, `pose_confidence`, `facing_status`) is reported in `quality` and never weighted into the score.
- If a core component is null the score is null. A re-normalised value is returned only as `partial_score` together with `missing_components`.
- The core uses tracking and pose only. A context variant adds event pressure and must not be evaluated against outcomes that reuse that pressure.
- Goals, goal-side geometry and bearings use the period-specific attacking direction.
- No empirical evaluation of the score exists. It is labelled experimental wherever it appears.

Also derived, without a version of their own: the absolute angle between resolved facing and the bearing to the ball, the attacker or the own goal, and the goal-side indicator (how far the defender projects between the relevant attacker and the own goal).

## Movement, space and awareness

| Metric | Version | Lineage | Measures | Quality or confidence field |
|---|---|---|---|---|
| Causal velocity | `kinematics_v1` | DERIVED | Least-squares slope of 10 Hz positions over the last 0.4 s | complete window of 5 detected samples |
| XY arrival time and reachable disk | `reach_xy_v1` | EXPERIMENTAL | Time to reach a point under a drag motion model after a 0.2 s reaction delay; the reachable set at a horizon is a disk | `incomplete_velocity_window`; calibrated at a 1 s horizon only |
| Pose arrival time | `reach_pose_v1` | EXPERIMENTAL | The XY time plus a turn cost that grows with the angle between torso facing and the target direction | needs resolved facing; `calibrated: false` |
| Pose-adjusted arrival advantage (PAAA) | `tactical_metrics_v1` | EXPERIMENTAL | How body orientation changes who reaches a point first, in seconds | unavailable unless both facings are resolved |
| Defensive recovery debt (DRD) | `tactical_metrics_v1` | EXPERIMENTAL | Extra estimated time to reach the cover point attributable to body orientation | unavailable without resolved facing |
| Movement preparation lead time (MPLT) | `tactical_metrics_v1` | EXPERIMENTAL | How long before a turn above 45 degrees the facing already pointed within 30 degrees of the new heading; descriptive timing, not intent | a gap over 120 ms breaks the run |
| Cover point | `tactical_metrics_v1` | DERIVED | The goal-side point 2 m from the attacker towards the defended goal | period-specific defended goal |
| Valued space capture (VSC), space denial contribution (SDC) | `tactical_metrics_v1` | EXPERIMENTAL | Value-weighted area an attacking team controls where a player is its earliest arrival; the change when a defender is removed (a model counterfactual, not a causal effect) | `status` |
| Contest and accessible space | `interception_v1` | EXPERIMENTAL | Which team reaches a point first relative to the ball, with the ball moving straight at constant speed | `status`, counts of players without a usable state |
| Visual access (`p_visible`) | `visual_access_v1` | EXPERIMENTAL | An estimate of whether a bearing lies in the field of view of the head direction, `p_fov x (1 - occlusion)` | `spread_deg` from head joint error |
| Passing options | `opportunities_v1` | EXPERIMENTAL | Every teammate as an option at decision time: line margin, receiver advantage, feasibility and a geometric value gain | `feasible` null when a margin cannot be computed |
| AOE, OAG, PRIT | `opportunities_v1` | EXPERIMENTAL | Value-weighted visible or not-visible options, and seconds between the last sample with `p_visible` of at least 0.5 and the reception | unavailable without visual access |
| Directional readiness index and spatial influence | `dri_v1`, `pad_pc_v1` | EXPERIMENTAL | Hypothesis-driven posture, directional and contextual readiness, and pose-augmented spatial influence in score points | component scores, unavailable reasons and quality travel with the output |

**Reachability.** The XY model (a drag motion model after a reaction delay) bounds where a player can be. Its fitted capacities are calibration parameters, not physiological estimates: reaching 95 % held-out coverage at 1 s needed capacities about 1.5 times the observed 99.5th percentiles, and the same scale is miscalibrated at other horizons. The pose variant adds a turn cost; its turn parameters were unstable across folds, so the pose metrics stay experimental.

**Visual access.** The head direction comes from `facing_v2`'s label-free head signal. The uncertainty is a uniform spread of half-width `atan(p90 error / head vector length)`, clipped at 45 degrees. The field of view is 1 within a central half-angle of 45 degrees (narrowing by 3 degrees per m/s of speed, to at least 25 degrees) and falls linearly to 0 at 100 degrees. Nearer players occlude an angular interval of half-width `atan(0.25 m / distance)`. These constants are project assumptions, not a reproduction of a published model, and a sensitivity analysis is required. The model estimates geometric access; it cannot establish gaze, attention or perception.

**Defensive Twin snapshots.** A snapshot is bounded to one recorded tracking sample (at most 99 ms old), within one period. Velocity is the five-sample slope; acceleration is the difference of two causal velocities 0.4 s apart. Pose is the latest measured observation at or before the frame and at most 39 ms old. The comparison holds roster and grid fixed: the baseline progresses from rest through velocity and bounded acceleration, and the pose variant uses resolved facing, a cosine turn cost and directional capacity. A player whose heading is unresolved keeps their tracking-only surface; the team view reports how many players that is. Observed movement one horizon later is a separate overlay and never feeds a model.

## Physical demand review

| Metric | Version | Lineage | Measures |
|---|---|---|---|
| Physical load | `demo_physical_risk_v0_1` | DERIVED | Distance, high-speed running (from 5.5 m/s), sprint distance (from 7.0 m/s), sprint starts and peak speed from adjacent valid steps (0.05 to 0.25 s apart, 0 to 12 m/s) |
| Acceleration counts | `demand_samples_v1` | DERIVED | Samples above +3.5 and below -3.5 m/s2, counting consecutive samples |
| Pose summary | `demo_physical_risk_v0_1` | DERIVED | Coverage, confidence and error summaries of observed pose rows |
| Review score | `demo_physical_risk_v0_1` | EXPERIMENTAL | A within-match percentile triage score; null under 15 valid tracking minutes |

The review is descriptive and for triage. It is not an injury prediction or a medical finding.

## Supporting definitions

| Version | What it is |
|---|---|
| `event_windows_v1` | Deterministic windows around Dynamic Events; never cross a period |
| `anchors_v1` | Leakage-controlled player anchors for the movement experiments |
| `decisions_v1`, `choice_pose_v1` | Pass decisions with outcome-independent choice sets, and the pose arm of the choice model |
| `frame_state_v1` | Period-aware snapshot of one tracking frame |
| `evaluation_v1`, `ablation_v1` | Grouped splits, block bootstrap, and the pose-versus-tracking ablations |
| `case_rule_v1` | The pre-declared rule for which engagements may be shown as case studies |
| `post_match_report_v1` | The post-match report |
| `episode_v1`, `episode_list_v1`, `insights_v1` | Duel bundles for the tactical board, the duel list and curated findings |
| `model_register_v1` | The model cards and their recorded numbers |
| `source_contract_v1`, `derived_v1`, `store_contract_v2` | Source validators, the derived-table schema and the pipeline version on every derived row |

## How versions change

A changed formula, changed weights, a materially changed quality threshold, a changed target or relevant-attacker policy, or smoothing that changes a feature's meaning forces a new version. Pure display formatting does not. In the store, versions coexist and are never overwritten; rebuilding a table from changed inputs under the same version fails with `VersionConflict`. A metric leaves *experimental* only after a pre-registered experiment shows held-out improvement over its baseline on both matches and its limitations are documented. No metric has been promoted so far.
