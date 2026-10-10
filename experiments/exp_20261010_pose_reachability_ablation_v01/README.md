# exp_20261010_pose_reachability_ablation_v01 — Does 3D pose improve short-horizon movement prediction beyond XY?

- **Protocol tasks:** P2-04, P2-07 (and the missingness part of EXP-009)
- **Status:** PRE-REGISTERED 2026-10-10. **Evidence run completed** on both verified
  full archives (clean commit `08d9436`; see "Evidence results" at the end).
  - S1 is **not met**.
  - S2 is **met**, with a small effect.
  - S3 is **not met**. Under a post-hoc like-for-like area comparison (same grid
    estimator as the pre-registration), the pose region is larger at 1.0 s on
    1996435, and 0.5 s is saturated. The 5–6 % tightening at 1.5–2 s is a post-hoc,
    horizon-specific observation, not a confirmatory result.
  - `smoke/` is the earlier sample-only pipeline check, flagged `not_evidence`.

## Research question and hypothesis
H1: torso orientation measured from 3D pose (facing_v2) carries information about a
player's movement over the next 0.5–2.0 s that is not already contained in causal XY
kinematics. H0: adding pose features does not improve held-out prediction.

## Unit, eligibility, features (decided before data access)
- Anchors: identical definition to `exp_20261010_reachability_xy_baseline_v01`
  (`app/anchors.py`), restricted to anchors whose measured pose observation at exactly
  `(period, t0)` yields `facing_status = resolved`. All ablation arms use the
  **same** anchor set (complete case for the largest feature set used by that analysis).
- XY features: causal velocity, causal acceleration over 0.5 s, signed angle between
  acceleration and velocity.
- Pose arms: **+torso** (sin/cos of signed facing − velocity angle, |offset|);
  **+head** (sin/cos of head − torso angle); **+full** (+ trunk twist, mean knee flexion,
  stance width, trunk lean). Pose features only from the observation at t0.
- Never used as predictors: phase labels, events, future samples.

## Analyses
A. **Direction change** (primary). Anchors with speed ≥ 2 m/s and displacement over
   1 s ≥ 0.5 m. Label = angle between v(t0) and the 1 s displacement > 45°.
   L2 logistic regression (λ = 1) per arm, standardized on the training match.
B. **Displacement residual.** Anchors with speed ≥ 1 m/s (heading defined). Per
   horizon, least-squares residual models on top of the damped model (β fitted on
   train), with residuals expressed along/across the current velocity:
   XY-residual (intercept, speed·h, along/across acceleration·h²) vs XY-residual +
   pose terms (cos/sin/|·| of facing − velocity angle and cos/sin of head direction
   relative to velocity, each × speed·h).
C. **Reachability tightness.** XY disk vs pose `additive_turn` with
   (φ_free, ω) chosen on the training match from {30, 45, 60}° × {300, 500, 800}°/s by
   minimum mean area at 95 % coverage; scale calibrated per horizon on train; report
   test coverage and area (area on a 0.5 m grid; 2,000 seeded test anchors per fold and
   horizon; the pose parameter grid is selected on 200 seeded training anchors).
   Scales are capped at 3.0; a capped scale is reported as `calibration_saturated`
   and that comparison is not interpreted.
D. **Missingness bias.** XY damped-model error, speed, pitch region and possession
   state for anchors with vs without resolved facing.

## Splits and statistics
Leave-one-match-out (2 folds). 95 % CIs by block bootstrap over player×period
(1,000 resamples, seed 20261010). Paired per-anchor differences for arm comparisons.

## Pre-registered success criteria
- **S1 (supports H1):** in analysis A, mean per-anchor log-loss of +torso is lower than
  XY with the paired 95 % CI excluding 0 on **both** held-out matches.
- **S2:** in analysis B, +pose reduces mean displacement error at h ≥ 1.0 s with CI
  excluding 0 on both held-out matches.
- **S3:** in analysis C, the pose model reaches 95 ± 3 % test coverage with smaller
  mean area than the XY disk on both held-out matches.
- If none of S1–S3 holds, the result is reported as **negative/inconclusive** for
  this data; arms beyond +torso are interpreted only if +torso already helps.
- Analysis D is descriptive; any imbalance > 0.2 m in median XY error or > 10 pp in
  any stratum share is reported as a threat to validity.

## Harness validation (synthetic, before any evidence data)
`tests/test_ablation.py`: in a synthetic world where facing drives turns, analysis A
finds the torso arm better than XY with the paired CI below zero on both folds and
analysis B finds pose residual error lower; in a world where facing is noise, no CI
falls below zero (no manufactured signal). The first draft of analysis B (absolute-frame
facing terms) failed this check and was replaced by the velocity-frame design above
before the pre-registration was committed.

## Pipeline smoke test (official sample only — NOT evidence)
`smoke/` holds a run on the 12.3 s official sample (one match, one phase, 715 anchor
rows with resolved facing; in-sample fit and evaluation because only one match has
pose). It verifies that all four analyses execute on real pose payloads. Its numbers
must not be cited or interpreted.

## Known limitations (before results)
Two matches, one league; camera-visible players only; pose and tracking are produced
separately (sample median XY offset 0.36 m); facing agreement is internal consistency
of one estimator; turn parameters are not biomechanically identified.

## Reporting additions, fixed 2026-10-10 before the evidence run (criteria unchanged)

Added while the full archives were still unavailable (no evidence result existed):
analysis A also reports, for every arm on the held-out match, a
reliability table (10 equal-width bins) and the expected calibration error. These are
descriptive and do not enter S1–S3.

## Run log
- **Attempt 1 (2026-10-10, commit `8047e90`, both full archives):** aborted during data
  loading by a DuckDB out-of-memory error. The anchor query aggregated
  every joint payload (~3 M rows) before joining to the 1 s anchor grid. **No analysis
  ran and no metrics were produced.** Fix: pose rows are filtered to the anchor grid
  before aggregation (`app/anchors.py`). Anchors only exist on the grid, so the joined
  rows are identical (regression test `tests/test_anchors.py`). The pre-registration is
  unchanged.

## Evidence results (both full archives; run on clean commit `08d9436`)

**Inputs.** 439,871 anchor rows. 435,510 have a pose observation at exactly
`(period, t0)`, and 425,561 of those have resolved facing. Facing status counts:
resolved 425,561, unavailable 6,034, no measured pose observation 4,361, ambiguous 3,890,
conflict 25.
Anchors require a fully detected causal velocity window, so all are camera-visible
players. Leave-one-match-out throughout. 95 % CIs come from a block bootstrap over
player × period (1,000 resamples, seed 20261010).

### A. Direction change (primary, S1)
Label: a turn of more than 45° within 1 s, for anchors at speed ≥ 2 m/s with
displacement ≥ 0.5 m. 33,871 complete-case anchors. The event is rare (base rate
1.9 % / 2.3 %).

| Held-out | n | Arm | Log-loss | Brier | AUC | ECE | Log-loss − XY (paired 95 % CI) |
|---|---:|---|---|---|---|---|---|
| 1925299 | 16,102 | XY | 0.0620 | 0.0157 | 0.929 | 0.005 | — |
| | | +torso | 0.0616 | 0.0156 | 0.930 | 0.004 | −0.0004 [−0.0009, +0.0001] |
| | | +head | 0.0616 | 0.0157 | 0.931 | 0.004 | −0.0004 [−0.0010, +0.0002] |
| | | +full | 0.0609 | 0.0156 | 0.935 | 0.004 | −0.0011 [−0.0022, −0.0001] |
| 1996435 | 17,769 | XY | 0.0729 | 0.0178 | 0.911 | 0.003 | — |
| | | +torso | 0.0722 | 0.0177 | 0.913 | 0.003 | −0.0007 [−0.0012, −0.0002] |
| | | +head | 0.0719 | 0.0177 | 0.914 | 0.003 | −0.0010 [−0.0016, −0.0004] |
| | | +full | 0.0708 | 0.0175 | 0.919 | 0.003 | −0.0021 [−0.0030, −0.0012] |

**S1 is not met.** The +torso paired CI includes 0 on held-out 1925299. By the
pre-registered rule, the +head and +full arms are not interpreted, because +torso did
not help on both matches. The CIs below 0 for +full on both matches and +head on
1996435 are exploratory observations only (+head on 1925299 includes 0). The +torso
effect is about 0.7–0.9 % of log-loss; +full reaches 1.8–2.8 %, exploratory. All arms
are well calibrated (ECE ≤ 0.005).

### B. Displacement residual (S2)
333,849 anchors at ≥ 1 m/s. The XY residual model on top of the damped model already
cuts error by about 19–31 % at 1–2 s (about 40 % at 0.5 s). The pose terms add the
following:

| Held-out | h | n | XY residual error (m) | Pose − XY (mm, paired 95 % CI) | Relative |
|---|---|---:|---|---|---|
| 1925299 | 1.0 s | 40,352 | 0.568 | −5.5 [−6.8, −3.8] | −1.0 % |
| | 1.5 s | 38,814 | 1.181 | −12.2 [−14.8, −9.0] | −1.0 % |
| | 2.0 s | 37,415 | 1.958 | −20.1 [−23.9, −15.5] | −1.0 % |
| 1996435 | 1.0 s | 44,329 | 0.587 | −7.9 [−9.2, −6.6] | −1.3 % |
| | 1.5 s | 43,238 | 1.225 | −16.4 [−19.1, −13.7] | −1.3 % |
| | 2.0 s | 42,034 | 2.043 | −25.7 [−30.1, −21.4] | −1.3 % |

(At 0.5 s: −1.3 mm and −2.0 mm, CIs also exclude 0.) **S2 is met.** The improvement
is consistent but small, roughly 1 % of the residual error.

### C. Reachability tightness (S3)
**As run (pre-registered code):**
- At 0.5 s, the pose calibration is saturated at the 3.0 scale cap (coverage
  76–77 %), so that comparison is not interpreted.
- At 1.0, 1.5 and 2.0 s, the pose model's coverage is 93.7–96.1 %, inside 95 ± 3 %.
  Its reported area is 5–8 % smaller than the XY disk on both matches.

**Defect in the as-run comparison, found when reading the results.** The XY area was
computed analytically (πr², over all test anchors), while the pose area was
grid-counted at 0.5 m on a 2,000-anchor seeded sample. The pre-registration specifies
"area on a 0.5 m grid; 2,000 seeded test anchors" for the comparison.

**POST-HOC like-for-like check, not pre-registered**
(`scripts/experiments/posthoc_tightness_like_for_like.py`,
`posthoc/tightness_like_for_like.json`). Both models are measured with the same grid
estimator on the identical seeded sample. The run's pose areas are reproduced exactly,
and the scales and pose parameters are the run's own.

| Held-out | h | Pose area (m²) | XY area, same estimator (m²) | Pose − XY (paired 95 % CI) | Relative | Coverage XY / pose |
|---|---|---|---|---|---|---|
| 1925299 | 1.0 s | 12.61 | 13.01 | −0.39 [−0.50, −0.29] | −3.0 % | 95.9 / 95.6 % |
| | 1.5 s | 45.85 | 48.25 | −2.40 [−2.69, −2.13] | −5.0 % | 96.0 / 95.9 % |
| | 2.0 s | 109.11 | 116.25 | −7.14 [−7.56, −6.74] | −6.1 % | 96.2 / 96.1 % |
| 1996435 | 1.0 s | 11.86 | 11.77 | **+0.09 [+0.01, +0.16]** | **+0.7 %** | 94.0 / 94.1 % |
| | 1.5 s | 42.95 | 45.00 | −2.06 [−2.32, −1.83] | −4.6 % | 93.9 / 94.1 % |
| | 2.0 s | 99.13 | 105.50 | −6.37 [−6.86, −5.91] | −6.0 % | 93.6 / 93.7 % |

**S3 is not met.** The pre-registered rule names no horizon, so it applies to every
interpretable horizon.
- **1.0 s:** under the like-for-like grid estimator, the pose area on 1996435 is
  *larger* (+0.7 %, CI above 0). The as-run "smaller" came from the estimator
  mismatch.
- **0.5 s:** saturated, so not interpretable, as pre-registered.
- **1.5 s and 2.0 s:** the pose region is 4.6–6.1 % smaller on both matches at matched
  coverage. This is a **post-hoc, horizon-specific observation**, not a confirmatory
  result. The selected turn parameters vary by fold and horizon (free angle 30–60°,
turn rate 300–800°/s). They are calibration knobs, not biomechanical estimates.

### D. Missingness bias (descriptive, 1 s anchors)
96.7 % of the 111,708 anchors have resolved facing. The 3,638 without it compare as
follows:
- **Median damped error:** 0.745 m vs 0.639 m, a difference of 0.11 m, under the
  0.2 m threshold.
- **Median speed:** 1.6 m/s vs 2.0 m/s.
- **In possession:** 36.0 % vs 39.8 %.
- **Pitch-third shares**, using raw pitch-fixed x (not attack-normalized; the code
  bins tracking x): low-x 34.4 % vs 25.7 %, **middle 25.3 % vs 41.8 %**, high-x
  40.2 % vs 32.5 %. The middle-third gap is 16.4 pp, above the 10 pp threshold, and
  **is reported as a threat to validity**.
- **Weight:** the group is small (3.3 %), so its leverage on A–C is limited.

A–D concern detected players only (see `exp_20261010_pose_coverage_v01`).

### Interpretation
- **Confirmatory (S1–S3):** only S2 is met. Measured torso and head orientation
  carry real but **small** information about short-horizon movement beyond causal XY
  kinematics: displacement error drops by about 1 % at 1–2 s.
- **S1 is negative/inconclusive.** The pre-registered primary test, predicting > 45°
  direction changes from torso facing, fails on one of the two matches.
- **S3 is not met.** The 5–6 % tighter reachable region at 1.5–2 s is a post-hoc,
  horizon-specific observation.
- Nothing here establishes a causal or coaching-relevant effect.
- The pose reachability metrics (PAAA, DRD, MPLT) stay **EXPERIMENTAL**. The movement
  gain is too small, and the turn parameters too unstable, to promote them.
