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

