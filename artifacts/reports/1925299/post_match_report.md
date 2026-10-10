# Post-match report: Brisbane Roar FC 0–1 Perth Glory Football Club

Match `1925299` · 2024-12-21 · report `post_match_report_v1` · generated 2026-10-10T17:09:32Z · code `e4033cd`

> All analytics are EXPERIMENTAL. Observed = tracking/events; estimated = pose-derived; model = reachability.
> Nothing here states what a player saw, intended or should have done.

## Data coverage (descriptive)

- Tracking provides 1,054,724 player-frames at 10 Hz for 32 players; 57.9% are detected rather than extrapolated.
- Pose covers the full match: 4,902,560 player observations, 31.4% with joints; facing_v2 resolves 96.5% of those.
- Pose status: **full**

| Event window rule | Windows |
|---|---:|
| `engagement_start_m3p3` | 936 |
| `possession_end_m3p1` | 1,054 |
| `possession_start_m3p3` | 1,054 |
| `run_start_m2p2` | 498 |

## Held-out results for this match

- **comparative predictive** — Held out on this match, damped-velocity extrapolation (M2) predicts 1 s ahead with median error 0.63 m (95% CI 0.61–0.65), against 1.92 m for a static-position baseline. The calibrated reachable disk covers 95.7% of 1 s outcomes. (`exp_20261010_reachability_xy_baseline_v02`)
  - context: n: 54078; split: leave-one-match-out (trained on the other match); baseline: static position (M0); metric_version: reach_xy_v1; uncertainty: 95% block bootstrap over player x period; git_commit: c39c64eb3a0b6c636998d0286673f1d3eca3ec6f
- **comparative predictive** — Held out on this match, decision-time XY opportunity features identify the targeted teammate with top-1 accuracy 0.329, against 0.256 for the nearest teammate (paired difference +0.073, 95% CI +0.045 to +0.100). (`exp_20261010_pass_choice_xy_v01`)
  - context: n: 910; split: leave-one-match-out; baseline: nearest teammate (B1); uniform (B0); metric_version: opportunities_v1; inclusion: player_possession ending in a pass with a targeted teammate, both tracked 0.3 s before release; uncertainty: 95% block bootstrap over carrier x period; git_commit: 8ca9a697c92fce60abe8afe62effdf46d2d1575d
- **comparative predictive** — Held out on this match, adding torso facing to XY kinematics changes direction-change log-loss by -0.0004 (95% CI -0.0009 to +0.0001); the pre-registered criterion S1 needed a CI below 0 on both matches and is not met overall. Pose terms reduce the 1 s displacement error by 5.5 mm (1.0%; CI 3.8 to 6.8 mm), a small effect (S2 met overall). S3, reachable-area tightness, is not met. (`exp_20261010_pose_reachability_ablation_v01`)
  - context: n: {'direction_change': 16102, 'displacement_1s': 40352}; split: leave-one-match-out; baseline: XY kinematics (same anchors); inclusion: detected players with resolved facing_v2 at the anchor; metric_version: ablation_v1/facing_v2; uncertainty: 95% block bootstrap over player x period; git_commit: 08d9436bbbd22851664d8757675182d713ec136c
- **comparative predictive** — Held out on this match, in decisions where the carrier's head was measured, adding head-based visual-access features 0.3 s before release raises top-1 accuracy for the targeted teammate from 0.329 to 0.551 (log-likelihood gain +0.428, 95% CI +0.330 to +0.513; pre-registered criterion met). An exploratory analysis found the gain much smaller when the decision is taken 1.0-1.5 s before release, so it is mainly a late predictor. It is not evidence about awareness or perception. (`exp_20261010_pass_choice_xy_v01 (pose arm)`)
  - context: n: 809; split: leave-one-match-out; baseline: XY conditional logit on the same eligible decisions; metric_version: choice_pose_v1; inclusion: pass decisions with a measured carrier head within ±20 ms; uncertainty: 95% block bootstrap over carrier x period; git_commit: 08d9436bbbd22851664d8757675182d713ec136c

## Case studies (`case_rule_v1`)

936 engagement anchors; 155 eligible under the pre-declared rule.

| Eligibility funnel | Anchors |
|---|---:|
| eligible | 155 |
| facing not resolved | 25 |
| not detected at anchor | 70 |
| not in tracking at anchor | 1 |
| pose observation empty | 4 |
| pose uncertainty above threshold | 666 |
| too far from carrier | 15 |

**Representative (seeded random sample of eligible cases):**

- At 04:30 (period 1), T. Gomulka engages H. Van Der Saag (other) at 5.9 m. The estimated torso facing (facing_v2, confidence 100) is 3° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.00 s. (`9_43`)
- At 29:41 (period 1), T. Gomulka engages A. Zimarino (pressure) at 4.8 m. The estimated torso facing (facing_v2, confidence 97) is 37° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.00 s. (`9_276`)
- At 47:34 (period 2), K. Jelacic engages T. Ostler (recovery_press) at 4.6 m. The estimated torso facing (facing_v2, confidence 94) is 52° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.00 s. (`9_485`)

**Illustrative** (selected for the largest model recovery debt; illustrates the model, not a typical moment):

- At 11:08 (period 1), L. Herrington engages A. Faisal (recovery_press) at 1.5 m. The estimated torso facing (facing_v2, confidence 99) is 39° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.27 s. (`9_132`)

## Limitations

- Only two pose-enabled matches from one league; results are internal to them.
- Pose exists only for detected players and has substantial missingness.
- Pose and tracking are produced separately and may be slightly misaligned (median XY offset 0.36 m in the audit).
- Pose uncertainty varies by joint and frame; thresholds on p90_mae_cm are applied and reported.
- Torso facing has a 180-degree ambiguity resolved by facing_v2 (ADR-0005); unresolved frames are excluded, never guessed.
- DRS and the spec 31 metrics are project-defined and EXPERIMENTAL, not industry ground truth.
- Reachability parameters are coverage calibrations, not physiological capacities; pose turn parameters are uncalibrated.
- The 3D reconstruction is synthetic; it is not source video.

## Not claimed

- causal effects of players or actions
- player quality rankings
- what any player saw or perceived
- correctness of decisions
- medical or injury inference
