# exp_20261010_reachability_xy_baseline_v01 — XY-only short-horizon movement baseline

> **ERRATUM / SUPERSEDED (2026-10-10).** The v01 loader converted DuckDB NULLs with
> `np.asarray`, which turns masked numbers into **0**. For the 3.7 % of anchors without
> a previous 0.5 s velocity window, `vx_prev`/`vy_prev` became 0 and the derived
> acceleration became 2|v|. This inflated the fitted `a_max` (99.5th percentile), and
> therefore the reachable-disk shape (β = a_max / v_max) and the R coverage/area rows.
> M0/M1/M2 errors and criteria E1/E2 do not use these columns and are unaffected.
> Results are superseded by `exp_20261010_reachability_xy_baseline_v02`
> (`app.db.fetch_arrays`, regression test `tests/test_db_fetch.py`). v01 is kept
> unchanged below for the audit trail.


- **Protocol task:** P2-02 (tracking-only baseline), prerequisite for P2-07
- **Status:** pre-registered 2026-10-10 before any result was computed; results appended below
- **Pose used:** none (this is the baseline every pose-conditioned model must beat)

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

- Code: commit `c74ad5587b1f527d272e02fd66065aee8b1fe668`, clean worktree
  (`run.json`); command `python scripts/experiments/run_reachability_xy_baseline.py`.
- Data: tracking verified against upstream LFS oids at SkillCorner revision
  `4340d274572876239c154c90bc507a9b3250a656` (`data_manifest.json`).
- Config SHA-256 `19d01680a317d9751f792ec6a5ee2fe665a38496a2916190e5ac20eb392f717d`;
  seed 20261010; runtime ≈ 4 min; two identical runs (deterministic).
- Sample: 439,871 anchor×horizon rows (116,087 / 111,708 / 107,906 / 104,170 anchors at
  0.5 / 1.0 / 1.5 / 2.0 s). Rows are not independent: CIs use player×period blocks.

## 3. Results (held-out match; medians in metres; 95 % block-bootstrap CI)

| held-out | h | M0 static | M1 const. vel. | M2 damped | M2 − M1 (median) | R coverage | R mean area |
|---|---|---|---|---|---|---|---|
| 1925299 | 0.5 s | 0.96 | 0.21 | 0.22 | −0.001 [−0.002, −0.001] | 70.6 % | 0.4 m² |
| 1925299 | 1.0 s | 1.92 | 0.63 | 0.63 | −0.012 [−0.013, −0.011] | **95.9 %** | 14.2 m² |
| 1925299 | 1.5 s | 2.87 | 1.23 | 1.21 | −0.043 [−0.047, −0.040] | 99.0 % | 75.6 m² |
| 1925299 | 2.0 s | 3.77 | 1.98 | 1.92 | −0.104 [−0.109, −0.098] | 99.7 % | 217.4 m² |
| 1996435 | 0.5 s | 1.00 | 0.22 | 0.22 | −0.001 [−0.001, −0.001] | 69.5 % | 0.4 m² |
| 1996435 | 1.0 s | 1.99 | 0.65 | 0.65 | −0.010 [−0.011, −0.008] | **93.7 %** | 14.1 m² |
| 1996435 | 1.5 s | 2.97 | 1.27 | 1.25 | −0.039 [−0.043, −0.035] | 97.3 % | 71.0 m² |
| 1996435 | 2.0 s | 3.92 | 2.06 | 2.00 | −0.099 [−0.106, −0.092] | 98.5 % | 194.8 m² |

Fitted on the training match: β = 0.15 s⁻¹ in both folds; scaled `v_max` 8.91 / 7.41 m/s,
`a_max` 8.40 / 8.88 m/s², coverage scale 1.216 / 1.093.

Coverage of R at h = 1.0 s by speed at t0 (held-out 1925299 / 1996435):
< 2 m/s 98.3 % / 97.6 %; 2–5 m/s 94.3 % / 92.3 %; > 5 m/s **87.4 % / 74.1 %**.
In- vs out-of-possession medians and coverage differ by ≤ 0.08 m and ≤ 2 pp.

## 4. Evaluation against the pre-registered criteria

| Criterion | Result |
|---|---|
| E1 M2 < M1 median at 1.5 s and 2.0 s, CI excludes 0, both folds | **met** (−4 to −10 cm) |
| E2 M1 < M0 mean at every horizon, both folds | **met** (M1 − M0 mean −0.86 to −2.03 m, CIs exclude 0) |
| E3 R coverage at 1.0 s in [92 %, 98 %] on the held-out match | **met** (95.9 %, 93.7 %) |

## 5. Interpretation and limitations

1. **Baseline errors to beat.** A pose-conditioned model has to reduce the damped
   constant-velocity median error of 0.22 / 0.63–0.65 / 1.21–1.25 / 1.92–2.00 m at
   0.5 / 1 / 1.5 / 2 s, or tighten the reachable area at equal coverage.
2. **The XY reachable disk is miscalibrated across horizons.** One coverage scale fitted
   at 1 s gives about 70 % at 0.5 s and 98.5–99.7 % at 2 s: the disk grows faster
   with horizon than real displacement dispersion does, and at 0.5 s tracking noise
   dominates. Comparisons with a pose-conditioned model must therefore be made at
   matched coverage **per horizon**, not with one global scale.
3. **Fast players are under-covered** (74–87 % at > 5 m/s vs ≈ 98 % below 2 m/s).
   This is where direction changes at speed matter, and it is the subgroup where pose
   (torso facing relative to movement) could plausibly add information. That is a
   hypothesis for P2-07, not a finding.
4. Damping improves accuracy only slightly; most of the predictable displacement is
   captured by causal velocity.
5. Scope: detected (camera-visible) players only; two matches from one league; anchors
   on a 1 s grid. No causal or population-level claim is made.

## 6. Next experiment

P2-07 (pose ablation) re-uses these anchors, restricted to anchors with a resolved
facing (facing_v2), and compares XY-only vs XY + torso orientation vs full pose at
matched per-horizon coverage. **Blocked:** requires the full body-pose archives.
