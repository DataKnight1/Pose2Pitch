# exp_20261010_pass_choice_xy_v01 — Which teammate receives the pass attempt? (XY opportunity baseline)

- **Protocol tasks:** P3-03, P3-05, P3-06 (XY / event-only arm)
- **Status:** pre-registered 2026-10-10 before any decision was built; completed — C1 and C2 met (section 4)
- **Pose used:** none. The pose arms (carrier's estimated visual access to each option,
  head–torso decoupling) are defined here but **blocked** on the full pose archives.

## Research question
Do outcome-independent geometric opportunity features computed at decision time
predict which teammate the ball carrier targets, beyond simple heuristics? This is the
baseline that a visual-access (pose) model must improve on.

## Decisions and choice sets
- Decision = Dynamic Events `player_possession` with `end_type = pass` and a
  `player_targeted_id` (SOURCE). Decision time `t_d = frame_end − 3` tracking frames
  (0.3 s before release), required in the same period as the event.
- Choice set = every teammate present in tracking at `t_d` (detected or extrapolated).
  Built only from the tracking state at `t_d` (positions; causal velocity over the 0.4 s
  window ending at `t_d`). SkillCorner `passing_option` annotations, EPV, pressure and
  any outcome field are **not** used.
- A decision is excluded when the carrier or the targeted teammate is not in tracking
  at `t_d` (count reported).

## Option features (opportunities_v1)
distance, progression and lateral offset (attack frame, m/10), line margin and receiver
advantage (s, clipped to [−2, 3]; missing → 0 plus a missing indicator), feasible flag,
territorial value gain (×10), receiver detected flag.

## Models
- B0 uniform: p = 1/n.
- B1 nearest teammate (ties split).
- CL conditional logit on all option features (L2 = 1, standardized on train).

## Splits and statistics
Leave-one-match-out. 95 % CIs by block bootstrap over carrier×period blocks (1,000
resamples, seed 20261010); paired per-decision differences.

## Pre-registered criteria
- **C1:** CL top-1 accuracy > B1 on both held-out matches (paired CI excludes 0).
- **C2:** CL mean log-likelihood of the chosen option > B0 on both held-out matches
  (paired CI excludes 0).
- **Pose arm (blocked):** adding visual-access features (p_visible and angle from the
  carrier's head for each option) increases held-out mean log-likelihood with paired CI
  excluding 0 on both matches. Otherwise reported as negative/inconclusive.

## Limitations stated in advance
The targeted teammate is a SkillCorner annotation; passes to space are attributed to a
player; extrapolated positions are model estimates; decisions are not independent
within a possession; this is description/prediction, not causal inference.

---

## 2. Run record
- Command: `python scripts/experiments/run_pass_choice_xy.py`
- Code: commit `8ca9a69`, worktree clean at start (`run.json: dirty_worktree = false`).
  `git_state_at_exit` is dirty because unrelated documentation was edited while the run
  was in progress. Modules are imported at start, so the run executed the committed code.
- Seed 20261010. Inputs and hashes: `data_manifest.json`. Parameters: `params.json`.
- An earlier run on the same data gave identical numbers. It recorded only the
  end-of-run git state, which was dirty, so the records were replaced by this clean run
  (`app/experiment.py` now captures git state at start).

## 3. Results (held-out match, 95 % block-bootstrap CI)
1,786 decisions with 10 candidate teammates each; 2 per match excluded (`period_mismatch`:
decision time falls in the other period); no decision lost to untracked carriers/targets.

| Held-out | n | CL top-1 | B1 nearest top-1 | B0 top-1 | CL top-3 | CL − B1 top-1 (paired) | CL − B0 mean log-lik (paired) |
|---|---:|---|---|---|---|---|---|
| 1925299 | 910 | 0.329 [0.294, 0.365] | 0.256 [0.225, 0.286] | 0.100 | 0.702 | **+0.073 [0.045, 0.100]** | **+0.471 [0.382, 0.559]** |
| 1996435 | 876 | 0.318 [0.288, 0.351] | 0.260 [0.224, 0.298] | 0.100 | 0.704 | **+0.058 [0.018, 0.098]** | **+0.513 [0.446, 0.585]** |

Descriptive: the targeted teammate was model-feasible (contest-margin pass-line test) in
85.3 % of decisions versus 57.2 % of all options.

Standardized coefficients (train folds): progression is the largest positive term
(1.69 / 2.06), then receiver advantage (0.90 / 0.76); distance is negative (−0.62 / −0.15).
Territorial value gain is negative (−0.57 / −0.99) while progression is positive. The
two are strongly collinear, so individual signs must not be interpreted. Both
missing-indicator columns are constant in these data (coefficient ≈ 0): no option had a
missing line margin or receiver advantage.

B1's log-likelihood (≈ −20) is not a meaningful probabilistic baseline. A deterministic
heuristic gives the chosen option p = 0 (clipped at 1e-12) whenever it is wrong. This is
why C2 was pre-registered against B0.

## 4. Criteria
- **C1 met:** the paired CL − B1 top-1 CI excludes 0 on both held-out matches.
- **C2 met:** the paired CL − B0 log-likelihood CI excludes 0 on both held-out matches.
- **Pose arm:** not run (blocked); no claim.

## 5. Interpretation and limitations
Decision-time XY opportunity geometry predicts the targeted teammate clearly better than
proximity or chance in both held-out matches. This sets the bar for a visual-access
(pose) model: it must improve held-out log-likelihood over **this CL**, not over the
weak baselines. Two matches from one league, with leave-one-match-out on two folds, is
internal validation only. Decisions within a possession are dependent; blocks are by
carrier×period. "Targeted" is a SkillCorner annotation. The model is predictive and
descriptive. It does not establish why players choose options, and it does not
describe what they perceived.

---

## 6. Pose-arm analysis plan (P3-06), fixed 2026-10-10 before any full pose data

Written while neither full body-pose archive was available in the build environment,
so no pose-arm result existed. It operationalizes the pose-arm criterion in section
"Pre-registered criteria" above, which is **unchanged**. Code:
`app/choice_eval.py` (`choice_pose_v1`), `scripts/experiments/run_pass_choice_pose.py`.
Outputs: `pose_arm/` (evidence) or `pose_arm/smoke/` (`not_evidence`).

- **Decisions and XY features:** identical to sections 1–5 (same 1,786 decisions, same
  10 option features, same decision time `frame_end − 3`).
- **Carrier head at decision time:** the carrier's nearest 25 Hz pose observation in the
  same period within **±20 ms** of the 10 Hz decision frame. This is an explicit rate
  conversion. A *measured* observation (joints present) is preferred over an empty one
  anywhere in the window. Then come the nearest |Δt|, the earlier timestamp, and
  `source_observation`, which keeps the choice deterministic for repeated time keys.
  Head direction is label-free
  (`head_estimate`: nose − ear midpoint, else nose − neck; joints gated at
  p90 ≤ 15 cm). Its uncertainty widens the field of view (`atan(p90 / head vector)`).
- **Eligibility:** a decision is *eligible* when that head direction exists. Otherwise
  its status is `no_pose_observation`, `pose_empty` or `head_unavailable`, and it is
  never imputed.
- **Pose features per option**, exactly as pre-registered: `p_visible` (field-of-view
  probability × (1 − occlusion by every other tracked player), carrier speed
  narrowing) and the angle between the head direction and the option, divided by 180.
  Vision constants come from `config/settings.json` `research.visual_access` and are
  recorded in `params.json`.
- **Primary comparison (the criterion):** nested conditional logits on the **identical
  eligible decision set**. XY (10 features) vs XY + pose (12 features); L2 = 1;
  standardized on train; leave-one-match-out. The statistic is the per-decision paired
  difference in log-likelihood of the chosen option (pose − XY). Its 95 % CI comes from
  a block bootstrap over carrier × period (1,000 resamples, seed 20261010). The
  criterion is met only if the CI lower bound is > 0 on **both** held-out matches. A
  fold with < 30 eligible decisions in train or test is reported as
  `insufficient_eligible_decisions`, and the criterion is then not met.
- **Secondary comparison (reported, not a criterion):** XY + pose vs the *established*
  XY model trained on all training decisions, scored on the same eligible test
  decisions. Also reported: Δ top-1 (paired CI).
- **Calibration (descriptive):** option-level reliability table (10 bins) and ECE for
  each model on the held-out match.
- **Missingness bias (descriptive):** the established XY model's held-out top-1 and
  log-likelihood for eligible vs ineligible decisions (CIs). Covariate shares and
  medians for both groups (carrier detected, chosen option feasible/detected, carrier
  speed, pass distance and progression, pass outcome). A share gap above 10 pp is
  flagged as a threat to validity. This applies to every binary share and to each
  pass-outcome category.
- **Not modelled:** head–torso decoupling is a decision-level quantity, which cancels
  in a conditional logit. It is reported descriptively only, and only for resolved
  torso facings, so |HTD| ≤ 90° by construction of facing_v2. No further pose arms,
  thresholds or subgroups will be added after results; any later idea is a new
  versioned experiment.
- **Interpretation rule:** if the criterion is not met, the result is reported as
  negative or inconclusive for these two matches, with the effect size and CI. A
  positive result supports "estimated visual access adds predictive information about
  the targeted teammate in decisions where the carrier's head is measured". It is
  limited to that eligible subset, and to its missingness profile. It does not support
  any claim about what a player saw.
- **Review before commit:** an adversarial review (four lenses, refutation-default
  verification) was run on this plan and its code before the commit. Its three
  confirmed minor findings were fixed above: measured-observation preference,
  deterministic tie-break, and pass-outcome flags. No pose data was involved.
