# exp_20261010_pose_reachability_ablation_v01 — Does 3D pose improve short-horizon movement prediction beyond XY?

- **Protocol tasks:** P2-04, P2-07 (and the missingness part of EXP-009)
- **Status:** PRE-REGISTERED 2026-10-10. **Not run on evidence data:** the full
  body-pose archives are unavailable in the execution environment (Hugging Face host
  denied). Only a pipeline smoke test on the official 12.3 s sample exists
  (`smoke/`, flagged `not_evidence`). No result below may be cited until a full run
  on both verified archives is recorded.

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
