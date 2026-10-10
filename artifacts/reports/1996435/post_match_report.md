# Post-match report: Sydney Football Club 4–1 Adelaide United Football Club

Match `1996435` · 2025-02-01 · report `post_match_report_v1` · generated 2026-10-10T17:09:33Z · code `e4033cd`

> All analytics are EXPERIMENTAL. Observed = tracking/events; estimated = pose-derived; model = reachability.
> Nothing here states what a player saw, intended or should have done.

## Data coverage (descriptive)

- Tracking provides 957,682 player-frames at 10 Hz for 30 players; 65.8% are detected rather than extrapolated.
- Pose covers the full match: 4,320,150 player observations, 36.4% with joints; facing_v2 resolves 97.7% of those.
- Pose status: **full**

| Event window rule | Windows |
|---|---:|
| `engagement_start_m3p3` | 1,025 |
| `possession_end_m3p1` | 1,005 |
| `possession_start_m3p3` | 1,005 |
| `run_start_m2p2` | 515 |

## Held-out results for this match

- **comparative predictive** — Held out on this match, damped-velocity extrapolation (M2) predicts 1 s ahead with median error 0.65 m (95% CI 0.63–0.67), against 1.99 m for a static-position baseline. The calibrated reachable disk covers 94.1% of 1 s outcomes. (`exp_20261010_reachability_xy_baseline_v02`)
  - context: n: 57630; split: leave-one-match-out (trained on the other match); baseline: static position (M0); metric_version: reach_xy_v1; uncertainty: 95% block bootstrap over player x period; git_commit: c39c64eb3a0b6c636998d0286673f1d3eca3ec6f
- **comparative predictive** — Held out on this match, decision-time XY opportunity features identify the targeted teammate with top-1 accuracy 0.318, against 0.260 for the nearest teammate (paired difference +0.058, 95% CI +0.018 to +0.098). (`exp_20261010_pass_choice_xy_v01`)
  - context: n: 876; split: leave-one-match-out; baseline: nearest teammate (B1); uniform (B0); metric_version: opportunities_v1; inclusion: player_possession ending in a pass with a targeted teammate, both tracked 0.3 s before release; uncertainty: 95% block bootstrap over carrier x period; git_commit: 8ca9a697c92fce60abe8afe62effdf46d2d1575d
- **comparative predictive** — Held out on this match, adding torso facing to XY kinematics changes direction-change log-loss by -0.0007 (95% CI -0.0012 to -0.0002); the pre-registered criterion S1 needed a CI below 0 on both matches and is not met overall. Pose terms reduce the 1 s displacement error by 7.9 mm (1.3%; CI 6.6 to 9.2 mm), a small effect (S2 met overall). S3, reachable-area tightness, is not met. (`exp_20261010_pose_reachability_ablation_v01`)
  - context: n: {'direction_change': 17769, 'displacement_1s': 44329}; split: leave-one-match-out; baseline: XY kinematics (same anchors); inclusion: detected players with resolved facing_v2 at the anchor; metric_version: ablation_v1/facing_v2; uncertainty: 95% block bootstrap over player x period; git_commit: 08d9436bbbd22851664d8757675182d713ec136c
- **comparative predictive** — Held out on this match, in decisions where the carrier's head was measured, adding head-based visual-access features 0.3 s before release raises top-1 accuracy for the targeted teammate from 0.319 to 0.490 (log-likelihood gain +0.439, 95% CI +0.386 to +0.489; pre-registered criterion met). An exploratory analysis found the gain much smaller when the decision is taken 1.0-1.5 s before release, so it is mainly a late predictor. It is not evidence about awareness or perception. (`exp_20261010_pass_choice_xy_v01 (pose arm)`)
  - context: n: 817; split: leave-one-match-out; baseline: XY conditional logit on the same eligible decisions; metric_version: choice_pose_v1; inclusion: pass decisions with a measured carrier head within ±20 ms; uncertainty: 95% block bootstrap over carrier x period; git_commit: 08d9436bbbd22851664d8757675182d713ec136c

## Case studies (`case_rule_v1`)

1025 engagement anchors; 183 eligible under the pre-declared rule.

| Eligibility funnel | Anchors |
|---|---:|
| eligible | 183 |
| facing confidence below threshold | 1 |
| facing not resolved | 33 |
| not detected at anchor | 42 |
| pose observation empty | 2 |
| pose uncertainty above threshold | 756 |
| too far from carrier | 8 |

**Representative (seeded random sample of eligible cases):**

- At 20:05 (period 1), A. Goodwin engages Léo Sena (recovery_press) at 6.6 m. The estimated torso facing (facing_v2, confidence 98) is 13° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.00 s. (`9_273`)
- At 35:12 (period 1), E. Alagich engages Léo Sena (pressing) at 7.6 m. The estimated torso facing (facing_v2, confidence 96) is 39° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.02 s. (`9_419`)
- At 82:28 (period 2), Isaias engages J. Kucharski (recovery_press) at 4.5 m. The estimated torso facing (facing_v2, confidence 91) is 31° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.00 s. (`9_900`)

**Illustrative** (selected for the largest model recovery debt; illustrates the model, not a typical moment):

- At 21:57 (period 1), A. Goodwin engages Léo Sena (other) at 1.5 m. The estimated torso facing (facing_v2, confidence 99) is 135° from the direction to the ball carrier. Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side cover point attributable to orientation is 0.24 s. (`9_290`)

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
