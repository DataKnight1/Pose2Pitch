# exp_20261010_reachability_xy_baseline_v02 — XY-only short-horizon movement baseline

- **Protocol task:** P2-02 (tracking-only baseline), prerequisite for P2-07
- **Supersedes:** `exp_20261010_reachability_xy_baseline_v01` (NULL-as-zero loader defect,
  see its erratum). Pre-registration, anchors, models, splits and success criteria are
  copied **unchanged** from v01; only the data loader changed.
- **Pose used:** none

## 1. Pre-registration

### Research question
How accurately does an interpretable XY-only motion model predict where a player will
be 0.5–2.0 s ahead, and how tightly can a calibrated reachable region bound that
position, on the two pose-enabled SkillCorner matches?

### Unit of analysis and eligibility
Player-anchor `(match, period, player, t0)` with `t0` on a 1-second grid of the match
clock (reduces autocorrelation). Eligible when the player is **detected** (not
extrapolated) at all five samples in `[t0 − 0.4 s, t0]` and at `t0 + h`, all in the
same period. Extrapolated positions are excluded as targets because they are
SkillCorner model output, not observations.

### Features at prediction time (no future information)
`p0` = position at t0; `v0` = causal least-squares velocity over `[t0 − 0.4 s, t0]`
(`app/kinematics.py`, kinematics_v1).

### Targets
Realized position `p(t0 + h)`, `h ∈ {0.5, 1.0, 1.5, 2.0}` s.

### Models
| ID | Definition | Fitted on training fold |
|---|---|---|
| M0 | static: `p̂ = p0` | — |
| M1 | constant velocity: `p̂ = p0 + v0·h` | — |
| M2 | damped velocity: `p̂ = p0 + v0·(1 − e^(−βh))/β` | β on grid 0.05–3.0 minimizing mean error over all horizons |
| R  | reach_xy_v1 disk (Fujimura & Sugihara), τ = 0.2 s | `v_max`, `a_max` = 99.5th pct of anchor speed / causal acceleration; scale `k` so coverage at h = 1 s is 95 % |

### Splits and statistics
- Primary: leave-one-match-out (train 1925299 → test 1996435 and vice versa).
- 95 % CIs: block bootstrap over `(match, period, player)` blocks, 1,000 resamples,
  seed 20261010. Paired differences use the same blocks.

### Pre-registered expectations (success criteria)
- **E1:** M2 median error < M1 median error at h = 1.5 s and 2.0 s on both held-out
  matches (paired CI excludes 0).
- **E2:** M1 mean error < M0 mean error at every horizon on both held-out matches.
- **E3:** calibrated R coverage at h = 1.0 s on the held-out match lies in [92 %, 98 %].
- **E4 (descriptive, no criterion):** coverage and mean disk area at the other horizons;
  errors by speed band (<2, 2–5, >5 m/s) and by possession state of the player's team.

### Failure modes considered in advance
Identity swaps (~3 % per SkillCorner) create large outliers → medians reported;
tracking jitter at 10 Hz → causal regression window; detection bias (only detected
players are eligible) → results describe camera-visible play only; possession state
from tracking is SkillCorner-derived context, used only for stratification.

### What this experiment cannot show
Anything about body pose. It establishes the baseline error and reachable-area
tightness that a pose-conditioned model must improve on (P2-07).

## 2. Run record

- Code: commit `c39c64eb3a0b6c636998d0286673f1d3eca3ec6f`, clean worktree (`run.json`);
  command `python scripts/experiments/run_reachability_xy_baseline.py`.
- Data: tracking verified against upstream LFS oids at SkillCorner revision
  `4340d274572876239c154c90bc507a9b3250a656` (`data_manifest.json`).
- Seed 20261010; runtime ≈ 1 min (anchor query optimized; identical 439,871 rows).
- Anchors: 116,087 / 111,708 / 107,906 / 104,170 at 0.5 / 1.0 / 1.5 / 2.0 s.
  3.7 % of anchors lack a previous velocity window; their acceleration is missing
  (NaN) and excluded from the `a_max` quantile.

## 3. Results (held-out match; medians in metres; 95 % block-bootstrap CI)

| held-out | h | M0 static | M1 const. vel. | M2 damped | M2 − M1 (median) | R coverage | R mean area |
|---|---|---|---|---|---|---|---|
| 1925299 | 0.5 s | 0.96 | 0.21 | 0.22 | −0.001 [−0.002, −0.001] | 68.0 % | 0.3 m² |
| 1925299 | 1.0 s | 1.92 | 0.63 | 0.63 | −0.012 [−0.013, −0.011] | **95.7 %** [95.3, 96.2] | 13.2 m² |
| 1925299 | 1.5 s | 2.87 | 1.23 | 1.21 | −0.043 [−0.047, −0.040] | 99.1 % | 75.1 m² |
| 1925299 | 2.0 s | 3.77 | 1.98 | 1.92 | −0.104 [−0.109, −0.098] | 99.8 % | 228.4 m² |
| 1996435 | 0.5 s | 1.00 | 0.22 | 0.22 | −0.001 [−0.001, −0.001] | 65.2 % | 0.3 m² |
| 1996435 | 1.0 s | 1.99 | 0.65 | 0.65 | −0.010 [−0.011, −0.008] | **94.1 %** [93.7, 94.6] | 12.3 m² |
| 1996435 | 1.5 s | 2.97 | 1.27 | 1.25 | −0.039 [−0.043, −0.035] | 98.5 % | 69.7 m² |
| 1996435 | 2.0 s | 3.92 | 2.06 | 2.00 | −0.099 [−0.106, −0.092] | 99.6 % | 210.6 m² |

Fitted on the training match: β = 0.15 s⁻¹; unscaled 99.5th-percentile `v_max`
7.33 / 6.78 m/s and `a_max` 4.95 / 4.79 m/s²; coverage scale 1.533 / 1.545, i.e.
effective `v_max` 11.2 / 10.5 m/s and `a_max` 7.6 / 7.4 m/s².

R coverage at 1.0 s by speed at t0 (held-out 1925299 / 1996435): < 2 m/s 98.0 / 97.0 %;
2–5 m/s 93.9 / 92.2 %; > 5 m/s **89.7 / 85.9 %**.

## 4. Evaluation against the pre-registered criteria

| Criterion | Result |
|---|---|
| E1 M2 < M1 median at 1.5 s and 2.0 s, CI excludes 0, both folds | **met** (−4 to −10 cm) |
| E2 M1 < M0 mean at every horizon, both folds | **met** (−0.86 to −2.03 m, CIs exclude 0) |
| E3 R coverage at 1.0 s in [92 %, 98 %] on the held-out match | **met** (95.7 %, 94.1 %) |

## 5. Interpretation and limitations

1. **Baseline to beat:** damped constant-velocity median error 0.22 / 0.63–0.65 /
   1.21–1.25 / 1.92–2.00 m at 0.5 / 1 / 1.5 / 2 s (held-out match).
2. **The XY reachable disk is misspecified in its horizon scaling.** Reaching 95 %
   coverage at 1 s requires capacities ~1.54× the observed 99.5th percentiles (an
   effective `v_max` of 10.5–11.2 m/s, above plausible sprint speeds), and the same
   scale gives only 65–68 % at 0.5 s but 99.6–99.8 % at 2 s. The scale absorbs tracking
   noise and model mismatch; the fitted capacities are calibration parameters, **not**
   physiological estimates. Pose-conditioned comparisons must use per-horizon
   calibration at matched coverage (as pre-registered for P2-07).
3. **Fast players remain under-covered** (86–90 % above 5 m/s vs 97–98 % below 2 m/s).
   This is the subgroup where torso orientation relative to movement could add
   information — a hypothesis for P2-07, not a finding.
4. Damping improves accuracy only slightly; causal velocity captures most of the
   predictable displacement.
5. Scope: detected (camera-visible) players; two matches; anchors on a 1 s grid. This
   is internal predictive validation on two matches, not external validation.
