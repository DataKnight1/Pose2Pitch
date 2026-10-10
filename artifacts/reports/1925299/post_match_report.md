# Post-match report: Brisbane Roar FC 0–1 Perth Glory Football Club

Match `1925299` · 2024-12-21 · report `post_match_report_v1` · generated 2026-10-10T02:49:50Z · code `0707f34` (dirty)

> All analytics are EXPERIMENTAL. Observed = tracking/events; estimated = pose-derived; model = reachability.
> Nothing here states what a player saw, intended or should have done.

## Data coverage (descriptive)

- Tracking provides 1,054,724 player-frames at 10 Hz for 32 players; 57.9% are detected rather than extrapolated.
- Pose covers the official ~12 s sample only (not representative of the match): 9,888 player observations, 50.1% with joints; facing_v2 resolves 98.2% of those.
- Pose status: **sample**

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
- **none** — Whether pose improves movement prediction: pre-registered, blocked on the full pose archives; no claim. (`exp_20261010_pose_reachability_ablation_v01`)

## Case studies (`case_rule_v1`)

936 engagement anchors; 0 eligible under the pre-declared rule.

| Eligibility funnel | Anchors |
|---|---:|
| no pose observation within offset | 848 |
| not detected at anchor | 70 |
| not in tracking at anchor | 1 |
| pose uncertainty above threshold | 2 |
| too far from carrier | 15 |

No anchor meets the rule; no case study is shown rather than relaxing the rule.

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
