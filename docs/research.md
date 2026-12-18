# Research

This page is the research record of Pose2Pitch: the question, how the experiments were pre-registered, and each experiment with its hypothesis, data, design, success criteria, recorded result and limits. The experiment records themselves are not committed; the pipeline regenerates them (see [Regenerating the records](#regenerating-the-records)).

## Question

**What does 3D body pose add beyond XY tracking?** Two predictive questions are tested on the two pose-enabled matches:

1. Does torso orientation improve short-term movement predictions (where a player will be 0.5 to 2 s later)?
2. Does head direction help identify the receiver of a pass?

Both are predictive questions, not measures of what a player perceived. Everything is computed from SkillCorner data only ([data](data.md)).

## How the experiments are run

- **Pre-registration.** For a confirmatory experiment, the hypotheses, eligibility rules, models, splits and success criteria were committed before results existed. A criterion, hypothesis or recorded outcome is never edited afterwards. A defect or a new idea becomes a new version (`exp_YYYYMMDD_<slug>_vNN`) with an erratum, and the superseded run is kept. For example, a first version of the XY baseline was superseded after a data-loading defect; its design was copied unchanged into v02, which is the only version cited here.
- **Exploratory and post hoc.** Analyses designed after a result are labelled *exploratory* or *post hoc* and are never confirmatory. Two follow-up experiments are exploratory because both matches had informed earlier work.
- **Evidence runs.** They execute on a clean commit with the full verified pose archives. A smoke run on partial data is flagged `not_evidence` and never cited. Evidence runners refuse partial pose themselves.
- **Leakage controls.** Models fit on one match and are evaluated on the other (leave-one-match-out, two folds). Features use only information available at decision time: causal velocities, no future samples, and no event-derived labels, phases, identifiers or outcomes as predictors.
- **Uncertainty.** 95 % intervals come from a block bootstrap (1,000 resamples; seed 20261010 unless stated), resampling blocks of player and period, carrier and period, or 30-second windows so that dependent samples stay together. Paired differences use the same blocks.
- **Records.** Each run writes its status, command, seed, configuration hash, git commit and dirty flag, parameters, input file hashes, environment and metrics.
- **Wording.** Results use the strongest wording the evidence supports and no stronger: *descriptive*, *associational*, *comparative predictive* (held-out improvement over a baseline under a stated split), and never *causal* from two observational matches. A headline result states the match ids, sample size, inclusion criteria, quality threshold, baseline, split, metric version and uncertainty.

## Summary of verdicts

| Experiment | Pre-registered | Verdict |
|---|---|---|
| Pose coverage and missingness | design fixed in the script | descriptive: 98.3 % of detected player-frames have pose |
| XY movement baseline (v02) | yes | E1, E2 and E3 met; disk miscalibrated across horizons |
| Pass-target choice, XY arm (v01) | yes | C1 and C2 met |
| Pass-target choice, pose arm (v01) | yes | criterion met; exploratory follow-up shows a late cue |
| Pose versus XY movement ablation (v01) | yes | S1 not met, S2 met (small), S3 not met |
| Defensive Twin engagement ablation (v01) | exploratory | no gain from posture at 1 s |
| PAD-PC reachability (v01) | exploratory | see the regenerated record |
| Layer validation (v02) | yes (criteria C1 to C3 in the runner) | point estimates below; read the regenerated record for criterion outcomes |

## Pose coverage and missingness (`exp_20261010_pose_coverage_v01`)

- **Question.** How much pose exists for the players analysed, how is it missing, and how sensitive is facing to the quality gates?
- **Unit.** A *detected* tracking player-frame on the 200 ms grid, the only grid where 10 Hz tracking and 25 Hz pose both have samples, so the join is exact on match, period, player and timestamp, and nothing is interpolated. Strata: match, period, team, attack-normalised pitch third, speed band, possession state and phase type. A sensitivity grid varies the facing joint gate (10 to 30 cm) and the disagreement threshold (60 or 90 degrees) on 50,000 seeded pose-present rows.
- **Result (descriptive).**

| Quantity | Value |
|---|---|
| Detected player-frames (200 ms grid) | 620,277 |
| Pose coverage overall | **98.3 %** (1925299: 98.0 %, 1996435: 98.6 %) |
| Range across strata | 96.1 % (set plays) to 99.5 % (transition) |
| Per-player coverage (62 players with 50 or more frames) | minimum 93.6 %, median 98.5 %, maximum 99.9 % |
| Facing resolved at the default gate (15 cm, 90 degrees) | **97.5 %**; ambiguous 1.0 %, unavailable 1.5 % |
| Resolved at 10 cm, 20 cm and 30 cm | 88.7 %, 99.2 %, 99.8 % |
| Usable joint groups | torso 96.0 %, head 95.7 %, stance 66.5 %, lower body 64.5 % |

- **Limits.** Coverage is near-complete *for detected players*. Tracking marks 58 % (1925299) and 66 % (1996435) of player-frames as detected; extrapolated players rarely have pose (2.7 % and 1.5 %). Pose analyses therefore apply to camera-visible players, and its missingness follows the broadcast camera, not the football. Facing resolution depends strongly on the joint gate, so pose results are conditional on it.

## XY movement baseline (`exp_20261010_reachability_xy_baseline_v02`)

- **Question.** How accurately does an interpretable XY-only model predict where a player will be 0.5 to 2.0 s ahead, and how tightly can a calibrated reachable region bound that position? No pose is used. This sets the baseline that a pose model must beat.
- **Data and design.** Anchors `(match, period, player, t0)` on a 1 s grid, eligible when the player is detected (not extrapolated) at all five samples of `[t0 - 0.4 s, t0]` and at `t0 + h` in the same period. Targets: the realised position at h of 0.5, 1.0, 1.5 and 2.0 s. About 104,000 to 116,000 anchors per horizon. Models: M0 static, M1 constant velocity, M2 damped velocity (damping fitted on the training match) and R, the `reach_xy_v1` disk with capacities from the 99.5th percentile of the training match and a scale giving 95 % coverage at 1 s. Leave-one-match-out.
- **Pre-registered criteria.**
  - E1: M2 median error below M1 at 1.5 s and 2.0 s on both held-out matches (paired interval excludes 0).
  - E2: M1 mean error below M0 at every horizon on both held-out matches.
  - E3: calibrated R coverage at 1.0 s on the held-out match within 92 % to 98 %.
  - E4: descriptive only (other horizons, speed bands, possession state).
- **Result.** E1, E2 and E3 are **met**.

| Held-out | h | M1 median error (m) | M2 median error (m) | R coverage | R mean area |
|---|---|---|---|---|---|
| 1925299 | 0.5 s | 0.21 | 0.22 | 68.0 % | 0.3 m2 |
| 1925299 | 1.0 s | 0.63 | 0.63 | **95.7 %** [95.3, 96.2] | 13.2 m2 |
| 1925299 | 1.5 s | 1.23 | 1.21 | 99.1 % | 75.1 m2 |
| 1925299 | 2.0 s | 1.98 | 1.92 | 99.8 % | 228.4 m2 |
| 1996435 | 0.5 s | 0.22 | 0.22 | 65.2 % | 0.3 m2 |
| 1996435 | 1.0 s | 0.65 | 0.65 | **94.1 %** [93.7, 94.6] | 12.3 m2 |
| 1996435 | 1.5 s | 1.27 | 1.25 | 98.5 % | 69.7 m2 |
| 1996435 | 2.0 s | 2.06 | 2.00 | 99.6 % | 210.6 m2 |

- **Limits.** Reaching 95 % coverage at 1 s needed capacities about 1.54 times the observed 99.5th percentiles (an effective top speed of 10.5 to 11.2 m/s), and the same scale gives only 65 to 68 % at 0.5 s and 99.6 to 99.8 % at 2 s. The fitted capacities are calibration parameters, not physiology. Fast players stay under-covered (86 to 90 % above 5 m/s against 97 to 98 % below 2 m/s). Damping helps only slightly: causal velocity carries most of the predictable displacement. The scope is camera-visible players in two matches, which is internal validation.

## Pass-target choice (`exp_20261010_pass_choice_xy_v01`)

- **Question.** Do outcome-independent features computed at decision time predict which teammate the ball carrier targets (XY arm), and does the carrier's measured head direction add to that (pose arm)?
- **Decisions.** A `player_possession` ending in a pass to a targeted player. The decision time is 0.3 s before release. The choice set is every teammate present in tracking at that time. SkillCorner's `passing_option` annotations, expected possession value, pressure and any outcome field are not used. 1,786 decisions with 10 candidate teammates each (2 per match excluded because the decision time falls in the other period).
- **Models.** B0 uniform, B1 nearest teammate, and a conditional logit (CL) on option geometry (distance, progression, lateral offset, line margin, receiver advantage, feasibility, territorial value gain, detection). Leave-one-match-out; blocks by carrier and period.

### XY arm

- **Criteria.** C1: CL top-1 accuracy above B1 on both held-out matches. C2: CL mean log-likelihood above B0 on both. Both with paired intervals excluding 0.
- **Result.** C1 and C2 are **met**.

| Held-out | n | CL top-1 | B1 nearest top-1 | CL minus B1 top-1 | CL minus B0 mean log-likelihood |
|---|---:|---|---|---|---|
| 1925299 | 910 | 0.329 [0.294, 0.365] | 0.256 | +0.073 [0.045, 0.100] | +0.471 [0.382, 0.559] |
| 1996435 | 876 | 0.318 [0.288, 0.351] | 0.260 | +0.058 [0.018, 0.098] | +0.513 [0.446, 0.585] |

The targeted teammate was feasible under the contest-margin test in 85.3 % of decisions against 57.2 % of all options. Coefficients of correlated features (progression and territorial gain) must not be interpreted individually.

### Pose arm (pre-registered, evidence run on both full archives)

- **Hypothesis.** Adding visual-access features (`p_visible` and the angle between the carrier's head and each option) increases held-out mean log-likelihood with a paired interval excluding 0 on both matches.
- **Eligibility.** The carrier's nearest 25 Hz pose observation within 20 ms of the decision frame, with a usable head direction (joints gated at 15 cm). 1,626 of 1,786 decisions (91.0 %) are eligible; the others are never imputed. Nested conditional logits are compared on the identical eligible set (10 XY features against 12 with pose).
- **Result.** The criterion is **met**.

| Held-out | n eligible | XY top-1 | XY + pose top-1 | Log-likelihood gain per decision |
|---|---:|---|---|---|
| 1925299 | 809 | 0.329 [0.293, 0.364] | **0.551** [0.506, 0.591] | **+0.428** [+0.330, +0.513] |
| 1996435 | 817 | 0.319 [0.288, 0.351] | **0.490** [0.451, 0.526] | **+0.439** [+0.386, +0.489] |

The angle from head to option has a much larger standardised coefficient than `p_visible`; the two features share one head direction, so this design cannot split the gain between them. The pose model is slightly less well calibrated (expected calibration error 0.009 and 0.014 against 0.005 and 0.008) but still well calibrated in absolute terms.

- **Missingness.** Eligibility follows camera visibility: the carrier is detected in 99.1 % of eligible decisions against 65.6 % of ineligible ones. The result applies to the 91 % of decisions with a measured head.
- **Claim level.** Comparative predictive. On these two matches, the carrier's measured head direction 0.3 s before release adds substantial predictive information about the targeted teammate. Nothing here supports a claim about what the carrier saw.

### Exploratory, post hoc: earlier decision times

Not pre-registered. Designed after the pose-arm result to ask whether the gain exists earlier in the possession. The same passes are evaluated at several decision times, restricted to possessions that began at least 1.5 s before release (723 decisions, 632 to 641 pose-eligible).

| Decision time before release | Log-likelihood gain, 1925299 | Log-likelihood gain, 1996435 |
|---|---|---|
| 0.3 s | +0.494 [+0.369, +0.600] | +0.547 [+0.463, +0.636] |
| 0.5 s | +0.404 [+0.286, +0.507] | +0.461 [+0.381, +0.538] |
| 1.0 s | +0.162 [+0.086, +0.232] | +0.176 [+0.109, +0.241] |
| 1.5 s | +0.058 [+0.020, +0.093] | +0.063 [+0.034, +0.096] |

The gain falls steeply away from release: about 82 to 84 % remains at 0.5 s, about a third at 1.0 s and about a tenth at 1.5 s. It is concentrated at 0.5 s or less before release, which fits a head turned towards the target while the pass is executed. A single head direction at one instant cannot separate that from earlier scanning. Measured head orientation is a strong *late* predictor of the pass target and a weaker one about a second earlier. These figures are exploratory and need confirmation on new matches before being cited as findings.

## Pose versus XY movement (`exp_20261010_pose_reachability_ablation_v01`)

- **Hypothesis.** H1: torso orientation measured from 3D pose carries information about movement over the next 0.5 to 2.0 s that is not already in causal XY kinematics. H0: it does not improve held-out prediction.
- **Data.** The same anchors as the XY baseline, restricted to anchors whose pose observation at exactly `(period, t0)` has resolved facing (425,561 of 439,871 anchor rows). Every arm uses the same anchor set. XY features: causal velocity, causal acceleration over 0.5 s and the angle between them. Pose arms: *+torso*, *+head* and *+full* (adds trunk twist, knee flexion, stance width and trunk lean). Pose features come only from the observation at `t0`.
- **Analyses and criteria.**
  - A (primary): anchors with speed of at least 2 m/s and displacement of at least 0.5 m; the label is a turn of more than 45 degrees within 1 s. **S1:** mean log-loss of +torso below XY with the paired interval excluding 0 on both held-out matches.
  - B: displacement residual models on top of the damped model for anchors at 1 m/s or more. **S2:** pose reduces mean displacement error at h of 1.0 s or more with the interval excluding 0 on both matches.
  - C: reachable-region tightness, XY disk against pose `additive_turn`, with a scale calibrated per horizon on the training match. **S3:** the pose model reaches 95 plus or minus 3 % coverage with a smaller mean area on both matches.
  - D (descriptive): missingness bias.
- **Results.**

| Criterion | Result | Detail |
|---|---|---|
| S1 | **not met** | +torso log-loss minus XY: -0.0004 [-0.0009, +0.0001] (1925299, includes 0) and -0.0007 [-0.0012, -0.0002] (1996435). About 0.7 to 0.9 % of log-loss. Base rate of the event 1.9 % and 2.3 %. |
| S2 | **met, small** | Pose minus XY displacement error at 1.0, 1.5 and 2.0 s: -5.5, -12.2 and -20.1 mm on 1925299 and -7.9, -16.4 and -25.7 mm on 1996435; all intervals exclude 0. About 1.0 % and 1.3 % lower. |
| S3 | **not met** | Under a like-for-like grid estimator the pose region is larger at 1.0 s on 1996435 (+0.7 %, interval above 0); 0.5 s is saturated at the calibration cap and not interpreted. |

By the pre-registered rule, the +head and +full arms are not interpreted because +torso did not help on both matches. Their intervals below 0 (for example +full on both matches) are exploratory observations only.

- **Post hoc, not pre-registered.** The as-run area comparison used different estimators for the two models (an analytic area for the XY disk and a grid count for the pose region). A like-for-like check with the same grid estimator on the identical sample found the pose region 4.6 to 6.1 % smaller at 1.5 and 2.0 s on both matches at matched coverage. This is a horizon-specific observation, not a confirmatory result; the selected turn parameters vary by fold and horizon (free angle 30 to 60 degrees, turn rate 300 to 800 degrees per second) and are calibration knobs, not biomechanics.
- **Missingness (D).** 96.7 % of 1 s anchors have resolved facing. Those without it differ in pitch-third shares (middle third 25.3 % against 41.8 %, a gap above the 10-point threshold, reported as a threat to validity). The group is small (3.3 %).
- **Interpretation.** Only S2 is met. Measured torso and head orientation carry real but small information about short-horizon movement beyond causal XY kinematics (about 1 % of displacement error at 1 to 2 s). The primary test fails on one of two matches. Nothing establishes a causal or coaching-relevant effect. The pose reachability metrics stay experimental.

## Defensive Twin engagement ablation (`exp_20261207_defensive_twin_v01`, exploratory)

- **Question.** Does posture improve prediction of one-second defender displacement during an on-ball engagement, over causal tracking kinematics?
- **Data.** Engagement anchors with a detected defender, complete detected velocity windows at `t` and `t - 500 ms`, a detected different-team carrier, and the exact detected defender position at `t + 1,000 ms` (300, 500, 1,500 and 2,000 ms are secondary horizons). The latest measured pose at most 39 ms old is used; features with missing or rejected joints stay unavailable, and head orientation is omitted from the torso resolver to isolate the arms. A 12 cm gate is a sensitivity analysis.
- **Models.** Ridge regression of forward and lateral displacement in a defender-to-carrier frame around the constant-velocity projection. Arms: M0 tracking, M1 +torso, M2 +posture (knee flexion, stance width, pelvis height, trunk inclination, hip-shoulder separation, knee asymmetry), M3 +torso and posture, M4 +head and visual access, M5 all. Fit on one match, test on the other. Intervals use 30-second blocks.
- **Primary criterion.** M2 against M0: the gain is described as consistent only if the upper paired interval of the M2 minus M0 error is below zero on both folds.
- **Result.** The findings page reports that adding posture to causal tracking raised the mean one-second error by 10.4 mm and 6.1 mm on the two held-out matches (about 0.882 m against 0.893 m, and 0.917 m against 0.923 m), with both intervals including zero. The criterion is **not met**: there is no evidence that posture sharpens the one-second forecast. Secondary outcomes (direction change, reactive acceleration, containment, possession gain, empirical readiness) and the exact intervals are in the regenerated record.
- **Limits.** Both matches informed earlier research, so this is an exploratory follow-up even when run on a clean commit. The labels do not establish time to arrival at counterfactual locations, calibrated interception probabilities, perceived information or causal effects. Intervals are within-match, not league-level.

## PAD-PC reachability and visual access (`exp_20261207_pad_pc_reachability_v01`, exploratory)

- **Question.** Does the directional arrival model (`pad_pc_v1`) cover the defender's observed endpoint using less pitch area than the acceleration-conditioned tracking model?
- **Design.** Engagement-start anchors as above. For each model and horizon (0.3 to 2.0 s; one second is the principal comparison), the arrival-time threshold is the upper 90 % quantile of the training match, applied unchanged to the other. Coverage and reached area (on a common 2 m grid within 24 m of the anchor) are compared on identical anchors, with 1,000 paired resamples of 30-second blocks.
- **Criterion.** A pose region counts as more efficient only if its held-out coverage is within 5 percentage points of tracking and its mean area is lower with a paired interval below zero in each match. A separate one-second analysis compares tracking-only and tracking-plus-visual-access prediction of observed containment (a detected carrier within 3 m with at most 1 m progression towards goal), reporting paired log loss, Brier score and ROC-AUC.
- **Result.** See the regenerated record. No result from this experiment is cited elsewhere in this documentation.
- **Limits.** The endpoint occurred under the player's actual decisions; coverage is a location diagnostic. Nothing here calibrates interception probabilities or establishes gaze, attention or a causal effect.

## Layer validation (`exp_20261213_layer_validation_v02`)

Checks the match-page layers against what happened, with each match reported separately.

- **Criteria in the runner.** C1: the space-control AUC for pass completion has a lower interval bound above 0.5 in both matches. C2: the threat surface built from one match agrees with the other (Spearman correlation of at least 0.7 and a lower bound above 0.5). C3: the surface value at the reception square separates completed passes that led to a shot from those that did not, with a lower bound above 0.5 in both directions (built from one match, tested on the other).
- **Point estimates the product shows.** Space control: AUC 0.82 and 0.74 for pass completion (the passing team had 81 % and 75 % of the control for completed passes against 41 % and 50 % for failed ones); SkillCorner's own completion model, which also knows the pass, does better. Threat surface: rank correlation 0.995 between matches; held-out AUC 0.94 and 0.91 for passes that led to a shot, against 0.93 and 0.90 for SkillCorner's own threat value of each pass. The one-second reach display holds 95.7 % and 94.1 % (from the XY baseline above).
- **Limits.** Space control uses fixed parameters and is not calibrated. The threat surface describes options that occurred in two matches. The intervals and the outcome of each criterion are in the regenerated record.

## Post-match reports

`scripts/research/build_reports.py` writes a post-match report per match (`post_match_report_v1`): data coverage as descriptive claims, held-out results where the match is the test match, blocked questions stated as no claim, case studies, limitations and what is not claimed. Every value is labelled observed, estimated or model, and the generator never produces perception, intent or correctness wording; a test scans the output for it.

Case studies follow a rule declared before looking at the data (`case_rule_v1`). Candidates are the engagement anchors. The first failed gate of each is recorded: the carrier is known; both players are detected at the anchor and at most 10 m apart; the defender has a pose observation within 20 ms; facing is resolved with confidence of at least 80; the worst core-joint error is at most 10 cm; a complete causal velocity window exists. Up to three eligible cases are sampled with a fixed seed as representative, and one case with the largest modelled recovery debt is shown as illustrative, labelled as chosen to illustrate the model, not as typical. The full funnel is always reported, and the rule is never relaxed after seeing the data.

## Limitations of the whole study

- Two matches from one league give internal validation only; results are not league-level or external.
- Pose exists almost only for camera-detected players (58 % and 66 % of tracked player-frames are detected).
- Pose and tracking are produced separately and may be slightly misaligned.
- Pose uncertainty varies by joint and frame, and facing checks measure the consistency of one estimator.
- Calibrated capacity and turn-cost parameters are not biomechanics.
- Head direction is not gaze. No result measures awareness or perception.
- The Defensive Readiness Score and the body-load flag are project-defined and unvalidated. There are no injury records in the data.
- The reconstruction is not source video.

## Regenerating the records

The full records are not committed. Regenerate them on a clean git commit with the full verified pose archives:

```bash
python scripts/research/run_pose_evidence.py
```

The chain stops at the first failure and runs, in order: download and hash verification, full-resolution processing, strict validation, the pose retention audit, derived tables, and then the experiments (XY baseline, XY pass choice, pose coverage, pose ablation, pose-arm pass choice, Defensive Twin, PAD-PC reachability, layer validation), the post-match reports and the release check. Records land in `outputs/experiments/<experiment_id>/` (status, parameters, input hashes, environment and metrics) and reports in `outputs/reports/<match_id>/`, all gitignored. Compare the regenerated metrics with the numbers above; each runner also runs alone, for example `python scripts/research/run_pose_coverage.py`. The post hoc analyses are `scripts/research/posthoc_pass_choice_offsets.py` and `scripts/research/posthoc_tightness_like_for_like.py`.

A fresh clone still shows the results: `pose2pitch/research/published_results.json` holds the aggregate metrics of each completed, non-superseded run (no player, event or timestamp values; a test enforces it) and a path-free subset of its run record. When the server starts, or the static demo is built, every experiment without a record is restored from it into `outputs/experiments/`, marked `PUBLISHED_SNAPSHOT`. A real rerun replaces the snapshot. After regenerating, refresh the bundle with `python scripts/research/publish_results.py`.
