# Reachability and Awareness Metrics (P2-06 / P3-04)

All metrics below are **EXPERIMENTAL**. None is scientifically validated; their status
is tracked in `delivery/tasks.json` and the experiment records. Units are SI; angles in
degrees in the pitch frame (0° = +x, counter-clockwise, tracking coordinates).
"Unavailable" always means an explicit `status: unavailable` with a reason — never a
default value, never a silent XY fallback for a pose-conditioned quantity.

## Building blocks

| Block | Version | Definition | Status |
|---|---|---|---|
| Causal velocity | kinematics_v1 | least-squares slope over `[t − 0.4 s, t]`, complete window required | tested |
| XY arrival time `T_xy(x)` | reach_xy_v1 | Fujimura & Sugihara drag model after a 0.2 s reaction delay (`app/reachability.py`) | internally validated as a coverage model at 1 s (exp `…xy_baseline_v02`) |
| Pose arrival time `T_pose(x)` | reach_pose_v1 | `additive_turn`: `T_xy(x) + max(0, φ − φ_free)/ω`; `directional_capacity`: capacities scaled by `g(φ)` | evaluated (exp `…pose_reachability_ablation_v01`): pre-registered S3 not met; 5–6 % tighter than XY at matched coverage for h ≥ 1.5 s only (post-hoc); turn parameters unstable across folds; EXPERIMENTAL |
| Torso facing | facing_v2 | chirality + label-free head consensus (ADR-0005) | tested |
| Visual access `p_visible` | visual_access_v1 | `p_fov × (1 − occlusion)` from head direction (`app/visual_access.py`) | implemented; perceptual validity unverifiable with permitted data |
| Opportunity | opportunities_v1 | teammate options at decision time with line margin, receiver advantage, feasibility, value gain | tested; XY choice model evaluated (exp `…pass_choice_xy_v01`) |
| Pose arm of pass choice | choice_pose_v1 | carrier head from the nearest 25 Hz observation within ±20 ms of the decision frame; per option `p_visible` and angle from head; nested conditional-logit comparison on identical eligible decisions (`app/choice_eval.py`) | evaluated on both full archives: pre-registered criterion met; exploratory decay shows a late cue (exp `…pass_choice_xy_v01`, sections 7–8) |

`φ` is the angle between resolved torso facing and the initial direction from the
post-reaction position to the target. Value proxy (geometric, not threat):
`v(x) = clip((s·x + L/2)/L, 0, 1)²` with `s` the attack sign.

## Metrics

### Pose-Adjusted Arrival Advantage (PAAA) — `tactical_metrics_v1`
`PAAA(x) = T_def,pose(x) − T_att,pose(x)` (s; > 0 favours the attacker), reported with
`ADV_xy(x) = T_def,xy(x) − T_att,xy(x)` and the difference. Interpretation: how much the
current body orientation of the two players changes who reaches `x` first under the
model. Uncertainty: inherits facing confidence and the uncalibrated turn parameters;
unavailable unless both facings are resolved. Baseline: `ADV_xy`.

### Defensive Recovery Debt (DRD) — `tactical_metrics_v1`
For defender `d`, relevant attacker `a` and own goal `g`, the cover point `c` lies 2 m
from `a` towards `g`. `DRD = T_pose,d(c) − T_xy,d(c)` (s, ≥ 0 by construction for
`additive_turn`). Interpretation: additional estimated time to reach a goal-side cover
position attributable to body orientation. Baseline: `T_xy,d(c)`.

### Movement Preparation Lead Time (MPLT) — `tactical_metrics_v1`
For a movement change (heading change > 45° within 0.6 s at ≥ 2 m/s) at time `t_c`
with new heading `h`, `MPLT = t_c − t_a`, where `t_a` is the earliest time within the
preceding 1 s from which resolved facing stays within 30° of `h` up to `t_c` (gaps in
resolved facing > 120 ms break the run). `None` when facing did not align first.
Interpretation: descriptive timing of torso re-orientation before a turn. Not a
measure of intent.

### Valued Space Capture (VSC) — `tactical_metrics_v1`
Value-weighted area (m² × value) of cells the attacking team controls
(`T_def − max(T_att, T_ball) > margin`) where the player is the attacking team's
earliest arrival. XY model by default. Baseline: equal share of controlled space.

### Space Denial Contribution (SDC) — `tactical_metrics_v1`
`SDC = V_att(without defender) − V_att(actual)`, the change in the attacking team's
valued accessible space when the defender is removed from the model. A model
counterfactual, **not** a causal effect of the player.

### Actionable Opportunity Exposure (AOE) and Opportunity Awareness Gap (OAG) — `opportunities_v1`
Over feasible options `i`: `AOE = Σ value_gain_i · p_visible_i`,
`OAG = Σ value_gain_i · (1 − p_visible_i)`. An option contributing to OAG is outside
the estimated field of view; it is **not** a confirmed missed opportunity.

### Pre-Reception Information Timing (PRIT) — `opportunities_v1`
Seconds between the last sample with `p_visible ≥ 0.5` for an object and the reception
time; `None` if never visible or if the evidence is broken by a gap > 200 ms.

### Head–Torso Decoupling (HTD) — `tactical_metrics_v1`
`HTD = |wrap(head − torso)|` in [0, 180]; head and torso directions from facing_v2.

### Awareness-to-Action Conversion (AAC) — `tactical_metrics_v1`
Descriptive per decision: whether the chosen option was feasible and estimated visible,
and its rank by `p_visible`. Aggregations must be reported as associations, not effects.

## Uncertainty policy

- `p90_mae_cm` is a p90 radius, not a Gaussian σ. Head-direction spread uses a uniform
  band `atan(p90 / head_vector_length)`; all thresholds have sensitivity grids.
- Pose-conditioned metrics are only computed with resolved facing; coverage of
  resolved facing must be reported next to any aggregate (exp `…pose_coverage_v01`).
- XY capacities are coverage calibrations, not physiology.

## Promotion

A metric can leave EXPERIMENTAL status only after its pre-registered experiment shows
held-out improvement over its baseline on both matches, its limitations are documented
and an ADR records the decision (`11_EXPERIMENT_STORE.md` promotion protocol).
