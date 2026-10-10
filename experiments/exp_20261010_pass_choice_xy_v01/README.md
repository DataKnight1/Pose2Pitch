# exp_20261010_pass_choice_xy_v01 — Which teammate receives the pass attempt? (XY opportunity baseline)

- **Protocol tasks:** P3-03, P3-05, P3-06 (XY / event-only arm)
- **Status:** pre-registered 2026-10-10 before any decision was built; XY arm completed, with C1 and C2 met (section 4). The pose arm was evidence-run on both full archives and its criterion is met (section 7). An exploratory decision-time analysis (section 8) shows the gain is concentrated at ≤ 0.5 s before release and much smaller earlier.
- **Pose used:** in the pose arm only (sections 6–8). Sections 1–5 are XY only.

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
- **Pose arm:** run on 2026-10-10 on both full archives; criterion met, see section 7
  (the criterion text above is unchanged).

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

---

## 7. Pose-arm results (P3-06): evidence run on both full archives

**Run record:** `pose_arm/` (`run.json`: commit `08d9436`, clean worktree; seed 20261010).
The decisions are the same 1,786 as sections 1–5. Section 6 is the analysis plan,
fixed before data.

**Eligibility.** 1,626 of 1,786 decisions (91.0 %) have a usable carrier head within
±20 ms:
- **1925299:** 809 eligible, 56 head unavailable, 45 empty pose;
- **1996435:** 817 eligible, 35 head unavailable, 24 empty pose.

All 1,626 joined observations are measured (offset −20 ms: 818, 0 ms: 806,
+20 ms: 2). Head method: nose–ear midpoint 1,606, nose–neck 20. The median head
uncertainty spread is 34.6°.

### Primary comparison: the pre-registered criterion
Nested conditional logits on identical eligible decisions (XY 10 features vs XY + pose
12 features). The held-out per-decision paired difference in log-likelihood of the
chosen option:

| Held-out | n eligible | XY top-1 | XY + pose top-1 | XY top-3 → +pose | Δ log-lik (pose − XY) | Δ top-1 |
|---|---:|---|---|---|---|---|
| 1925299 | 809 | 0.329 [0.293, 0.364] | **0.551** [0.506, 0.591] | 0.710 → 0.848 | **+0.428 [+0.330, +0.513]** | +0.222 [+0.181, +0.260] |
| 1996435 | 817 | 0.319 [0.288, 0.351] | **0.490** [0.451, 0.526] | 0.718 → 0.856 | **+0.439 [+0.386, +0.489]** | +0.170 [+0.123, +0.213] |

**Criterion met:** the CI lower bound is above 0 on both held-out matches.

Secondary comparison: against the established XY model trained on all decisions, the
gain is the same, +0.428 [+0.330, +0.513] and +0.444 [+0.388, +0.495].

Standardized pose coefficients (train folds):
- angle from head to option: **−1.15 / −1.09**;
- `p_visible`: +0.28 / +0.24.

The XY coefficients are similar to section 3 (progression 1.77 / 2.04). Descriptively,
the mean `p_visible` of the chosen option is 0.75, against 0.41 for the other options.

**Calibration (option-level ECE):**
- XY 0.005 / 0.008;
- XY + pose 0.009 / 0.014.

The pose model is slightly less well calibrated (higher ECE). Its reliability bins are
mixed, with over-confidence mainly in the highest-probability bins (0.8–1.0). It is
still well calibrated in absolute terms.

### Missingness bias (descriptive, pre-specified flags)

| | Eligible (n = 1,626) | Ineligible (n = 160) |
|---|---|---|
| Carrier detected | 99.1 % | 65.6 % (**+33.5 pp flag**) |
| Chosen option feasible | 86.5 % | 73.8 % (**+12.7 pp flag**) |
| Chosen receiver detected | 83.3 % | 62.5 % (**+20.8 pp flag**) |
| Median carrier speed | 2.38 m/s | 2.02 m/s |
| Median pass distance / progression | 14.7 m / 2.6 m | 16.7 m / 4.4 m |
| Pass outcome (successful) | 85.5 % | 80.0 % (< 10 pp) |

Pose eligibility follows camera visibility: the carrier is detected in 99 % of
eligible decisions against 66 % of ineligible ones. The established XY model's
held-out log-likelihood does not differ clearly between the two groups:
- **1925299:** −1.81 [−1.90, −1.73] eligible vs −2.00 [−2.23, −1.76] ineligible;
  top-1 0.331 [0.294, 0.369] vs 0.307 [0.226, 0.405];
- **1996435:** −1.79 [−1.87, −1.72] eligible vs −1.75 [−1.95, −1.54] ineligible;
  top-1 0.313 [0.280, 0.345] vs 0.390 [0.262, 0.500].

The result applies to the 91 % of decisions where the carrier's head direction was
measured (1,626 of 1,786), and to that subset's missingness profile as flagged above.
The carrier was tracking-detected in about 96 % of all decisions.

### Interpretation (claim level: comparative predictive)
- **The claim.** On these two matches, the carrier's measured head direction 0.3 s
  before release adds substantial predictive information about the targeted
  teammate, beyond decision-time XY opportunity geometry.
- **The size.** Top-1 accuracy rises from about 0.32 to 0.49–0.55, and the log-loss
  gain per decision is about 0.43 nats.
- **Where the signal sits.** Conditional on each other, the angle between the head
  and the option has a much larger standardized coefficient than `p_visible`. The two
  features are built from the same head direction and are correlated, so the
  pre-registered design cannot split the gain between them. A decomposition would be
  a new versioned experiment.
- **What it may be.** At 0.3 s before release, a head turned toward the target can
  be part of executing the pass, not a sign of earlier scanning. Section 8 tests this
  exploratively.
- **What is not claimed.** Nothing here supports a claim about what the carrier saw
  or perceived.

---

## 8. EXPLORATORY, POST-HOC: the pose gain at earlier decision times

**Not pre-registered.** This was designed after section 7 to ask whether the gain is
concentrated at release or present earlier in the possession.
- **Script:** `scripts/experiments/posthoc_pass_choice_offsets.py`.
- **Run:** clean commit `400660c`. A first run on commit `b888578` gave identical
  numbers, but it recorded a dirty worktree and miscounted the decision set, because
  event ids repeat across matches. Both were fixed before this run.
- **Outputs:** `pose_arm/posthoc/offset_*.json` and `offsets_summary.json`.
- **Decision set:** the same passes at every decision time, keyed by
  `(match_id, event_id)` and restricted to possessions that began ≥ 1.5 s before
  release. That is 723 decisions (722 at 1.5 s; intersection 722), of which 632–641
  are pose-eligible depending on the decision time.
- **Rules:** otherwise exactly the section 6 rules.

| Decision time before release | Held-out | n eligible | Δ log-lik (pose − XY) | Top-1 XY → XY + pose | Δ top-1 | Coef. angle / `p_visible` |
|---|---|---:|---|---|---|---|
| 0.3 s (pre-registered) | 1925299 | 321 | +0.494 [+0.369, +0.600] | 0.358 → 0.561 | +0.202 [+0.141, +0.262] | −1.06 / +0.59 |
| | 1996435 | 311 | +0.547 [+0.463, +0.636] | 0.315 → 0.514 | +0.199 [+0.144, +0.261] | −1.02 / +0.44 |
| 0.5 s | 1925299 | 323 | +0.404 [+0.286, +0.507] | 0.344 → 0.551 | +0.207 [+0.149, +0.268] | −1.12 / +0.37 |
| | 1996435 | 316 | +0.461 [+0.381, +0.538] | 0.320 → 0.494 | +0.174 [+0.101, +0.242] | −0.98 / +0.35 |
| 1.0 s | 1925299 | 332 | +0.162 [+0.086, +0.232] | 0.349 → 0.422 | +0.072 [+0.022, +0.120] | −0.77 / +0.12 |
| | 1996435 | 300 | +0.176 [+0.109, +0.241] | 0.297 → 0.367 | +0.070 [+0.016, +0.127] | −0.56 / +0.28 |
| 1.5 s | 1925299 | 337 | +0.058 [+0.020, +0.093] | 0.320 → 0.347 | +0.027 [−0.003, +0.055] | −0.41 / +0.11 |
| | 1996435 | 304 | +0.063 [+0.034, +0.096] | 0.283 → 0.293 | +0.010 [−0.028, +0.045] | −0.55 / −0.04 |

**Reading (exploratory, two matches):**
- **Steep decline.** The gain falls steeply as the decision moves away from release.
  At 0.5 s, about 82–84 % of the 0.3 s log-likelihood gain remains, at 1.0 s about a
  third, and at 1.5 s about a tenth.
- **What it fits, and what it can't separate.** The gain is concentrated at decision
  times ≤ 0.5 s before release, which is compatible with the head being oriented
  toward the target as the pass is executed. A single head direction at one instant
  cannot tell that apart from earlier scanning.
- **A small residual.** The log-likelihood gain stays above 0 at 1.0 s and 1.5 s. The
  top-1 gain is above 0 at 1.0 s (+7 pp), but its 1.5 s CI includes 0 on both
  matches.
- **Tactical meaning, so far.** Measured head orientation is a strong *late* predictor
  of the pass target, and a weaker one about 1 s before release. This analysis does
  not test whether any player uses such a cue.
- **Limits.** None of this measures awareness or perception. These figures are
  exploratory and need confirmation on new matches before being cited as findings.
