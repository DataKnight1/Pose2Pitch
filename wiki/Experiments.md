# Experiments

Every research result in Pose2Pitch comes from a record in the
[experiments folder](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments).
This page lists all of them: what each asked, whether it was pre-registered, what it
found and whether it counts as evidence. The headline results and what they mean are on
[Research and results](Research-and-Results); the metrics they test are on
[Metrics reference](Metrics-Reference), and the design decisions behind the pipeline are
on [Decisions](Decisions).

## How experiments work

The rules are in [AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md)
section 3, the procedure in the
[agent workflow](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/development/AGENT_WORKFLOW.md)
section 4, and the record contract in
[spec 11](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/11_EXPERIMENT_STORE.md).

- **Pre-registration first.** A confirmatory experiment commits its hypotheses,
  eligibility rules and success criteria in its `README.md` before results exist. The
  plan, the criteria and recorded outcomes are never edited afterwards; results are
  appended under the pre-registration.
- **Harness checked on synthetic data.** Before evidence data, the analysis must find a
  planted effect in a synthetic world and must not manufacture one from noise.
- **Held-out matches.** Models are fitted on one match and evaluated on the other, with
  decision-time features only and no event-derived labels as predictors.
- **Immutable records.** A record is never overwritten. A defect is corrected with an
  erratum in the old README and a new `_vNN`; the superseded run stays, and so do
  negative results.
- **Smoke runs are not evidence.** A pipeline check on partial data goes in `smoke/`
  with `not_evidence: true` and is never cited.
- **Post-hoc analyses are labelled.** An analysis designed after the confirmatory result
  goes in `posthoc/` and is reported as exploratory.
- **Evidence runs** execute on a clean commit with the full verified pose archives.
  Evidence scripts refuse a store without them.

A run is citable evidence only when `run.json` has `status: completed` and
`dirty_worktree: false`, `metrics.json` exists and is not `not_evidence`, and the
README is not marked SUPERSEDED. `load_evidence_run` in `app/experiment.py` applies this
rule for Insights, Match Studio and the post-match reports.

Wording follows the claim ladder of
[spec 27](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/27_ANALYTICAL_REPORTING.md):
descriptive, associational, comparative predictive; causal or universal claims are
avoided. `tested` means the software tests pass; it never means a result is
scientifically valid.

Each record holds `README.md`, `run.json`, `params.json`, `data_manifest.json`,
`environment.json` and `metrics.json`. Optional `smoke/`, `posthoc/` and arm folders
such as `pose_arm/` sit inside it.

## Catalogue

Rows follow the
[experiment registry](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/registry.md).
Rows marked ↳ are sub-records inside the folder above them. Where two values are
separated by a slash, they are for held-out match 1925299 / 1996435.

| Id | Question | Kind | Outcome | Status |
|---|---|---|---|---|
| [`exp_20261010_reachability_xy_baseline_v01`](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_reachability_xy_baseline_v01/README.md) | How well does an XY-only motion model predict where a player is 0.5–2.0 s ahead, and how tight is a calibrated reachable region? | Confirmatory, pre-registered | A NULL-as-zero loader defect inflated the fitted `a_max` and the reachable-disk coverage and area rows; the M0–M2 errors and E1/E2 are unaffected | Superseded by `_v02` (erratum in its README); not evidence, do not cite |
| [`exp_20261010_reachability_xy_baseline_v02`](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_reachability_xy_baseline_v02/README.md) | The same question, with the loader fixed | Confirmatory, pre-registered (copied unchanged from v01) | E1–E3 met; the XY reachable disk is miscalibrated across horizons (65–68 % coverage at 0.5 s, 99.6–99.8 % at 2 s) and under-covers players above 5 m/s (86–90 %) | Evidence (clean commit; tracking only) |
| [`exp_20261010_pass_choice_xy_v01`](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pass_choice_xy_v01/README.md) | XY arm: do decision-time XY opportunity features predict which teammate the ball carrier targets, beyond simple heuristics? | Confirmatory, pre-registered | C1 and C2 met on 1,786 decisions: conditional-logit top-1 0.329 / 0.318 against 0.256 / 0.260 for the nearest teammate | Evidence (clean commit) |
| ↳ [`pose_arm/`](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments/exp_20261010_pass_choice_xy_v01/pose_arm) | Do features from the carrier's head direction 0.3 s before release (`p_visible`, angle to each option) raise the XY model's held-out log-likelihood? | Confirmatory, pre-registered (criterion in the original README; analysis plan fixed before any full pose data, section 6) | Criterion met: Δ log-lik +0.428 [+0.330, +0.513] / +0.439 [+0.386, +0.489]; top-1 0.329 → 0.551 / 0.319 → 0.490, on the 1,626 of 1,786 decisions (91.0 %) with a measured head | Evidence (clean commit, both full pose archives) |
| ↳ [`pose_arm/smoke/`](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments/exp_20261010_pass_choice_xy_v01/pose_arm/smoke) | Does the pose-arm pipeline run on real pose payloads? | Smoke | Pipeline check on the official sample; its numbers must not be cited | Not evidence (`not_evidence: true`) |
| ↳ [`pose_arm/posthoc/`](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments/exp_20261010_pass_choice_xy_v01/pose_arm/posthoc) | Is the pose gain also present 0.5, 1.0 and 1.5 s before release? | Exploratory, post-hoc (not pre-registered) | The gain falls steeply: about 82–84 % of the 0.3 s log-likelihood gain remains at 0.5 s, about a third at 1.0 s, about a tenth at 1.5 s | Exploratory; needs confirmation on new matches before it is cited as a finding |
| [`exp_20261010_pose_reachability_ablation_v01`](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pose_reachability_ablation_v01/README.md) | Does torso orientation from 3D pose (facing_v2) improve 0.5–2.0 s movement prediction beyond causal XY kinematics? | Confirmatory, pre-registered | S1 (direction change, primary) not met; S2 met, small (about 1 % lower displacement error at 1–2 s); S3 (tighter reachable region) not met | Evidence (clean commit, both full pose archives) |
| ↳ [`smoke/`](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments/exp_20261010_pose_reachability_ablation_v01/smoke) | Do the four analyses run on real pose payloads? | Smoke | Run on the 12.3 s official sample with an in-sample fit; its numbers must not be cited | Not evidence (`not_evidence: true`) |
| ↳ [`posthoc/`](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments/exp_20261010_pose_reachability_ablation_v01/posthoc) | Does the reachable-area comparison hold when both models use the same grid estimator? | Exploratory, post-hoc (not pre-registered) | Pose region larger at 1.0 s on 1996435 (+0.7 %); 4.6–6.1 % smaller at 1.5–2.0 s on both matches | Exploratory; a horizon-specific observation, not a confirmatory result |
| [`exp_20261010_pose_coverage_v01`](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pose_coverage_v01/README.md) | How much of detected play has pose, is the missingness uneven, and how sensitive is facing_v2 to its quality gates? | Descriptive (design fixed in the script docstring and `params.json` before the evidence run; no success criteria) | 98.3 % of detected player-frames have pose (strata 96.1–99.5 %); facing_v2 resolves 97.5 %; lower-body features usable in about 65 % | Evidence (clean commit, both full pose archives) |
| ↳ [`smoke/`](https://github.com/DataKnight1/Pose2Pitch/tree/main/experiments/exp_20261010_pose_coverage_v01/smoke) | Does the coverage pipeline run? | Smoke | Run on the official sample; its numbers must not be cited | Not evidence (`not_evidence: true`) |

### Runs that left no citable record

- **Movement ablation, attempt 1** (commit `8047e90`): aborted during data loading by a
  DuckDB out-of-memory error. No analysis ran and no metrics were produced; the
  pre-registration was unchanged and the evidence run followed on clean commit
  `08d9436`.
- **Pass choice, XY arm:** an earlier run gave identical numbers but recorded only the
  end-of-run git state, which was dirty. Its records were replaced by the clean run, and
  `app/experiment.py` now captures the git state at start.
- **Pass choice, post-hoc offsets:** a first run on commit `b888578` gave identical
  numbers but recorded a dirty worktree and miscounted the decision set, because event
  ids repeat across matches. Both were fixed before the cited run on clean commit
  `400660c`.

### Re-running a record

Each README names its command. Running a runner rewrites its record in the working
tree: compare with `git diff`, restore with `git checkout -- experiments/`, and never
commit an overwritten record.

## Proposing an experiment

1. Open the **Experiment proposal** form from
   [new issue](https://github.com/DataKnight1/Pose2Pitch/issues/new/choose). It asks for
   the proposed id, the question and hypotheses (H1 and H0), the unit, eligibility and
   features, the success criteria and the tracking-only baseline, and the kind:
   confirmatory (pre-registered) or exploratory (post-hoc, reported as such).
2. Name it `exp_YYYYMMDD_<slug>_vNN`, for example
   `exp_20261010_reachability_xy_baseline_v02`. `app/experiment.py` rejects any other id.
3. Copy `experiments/TEMPLATE.md` to the new folder's `README.md`. Commit the hypothesis,
   eligibility, baseline, metrics, splits and success criteria before running on
   evidence data.
4. Run through `ExperimentRun`, append the results under the pre-registration, add a row
   to `experiments/registry.md`, and cite the run in the task's evidence.

A change to a committed plan is a new version, never an edit.
