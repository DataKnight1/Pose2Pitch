# Experiment registry

Human-readable index (`docs/spec/11_EXPERIMENT_STORE.md`). Machine-readable records
are each folder's `run.json`, `params.json`, `data_manifest.json`, `environment.json`
and `metrics.json`; `/api/provenance` lists them. "Pre-registered" means the README's
hypotheses and success criteria were committed before results existed.

| ID | Question | Pre-registered | Status | Result |
|---|---|---|---|---|
| `exp_20261010_reachability_xy_baseline_v01` | XY movement baseline | yes | **superseded** (NULL-as-zero loader defect, see erratum) | do not cite |
| `exp_20261010_reachability_xy_baseline_v02` | XY movement baseline (P2-02) | yes (copied unchanged from v01) | completed, clean commit | E1–E3 met; disk miscalibrated across horizons; fast players under-covered |
| `exp_20261010_pass_choice_xy_v01` | XY pass-target choice; pose arm (P3-06) | yes (pose-arm plan fixed before data, section 6) | completed, clean commits | XY: C1, C2 met. **Pose arm: criterion met**, Δ log-lik +0.43 [0.33, 0.51] / +0.44 [0.39, 0.49], top-1 0.33 → 0.55 / 0.32 → 0.49 on 91 % eligible decisions. *Exploratory* (section 8): ~90 % of the gain disappears by 1.5 s before release, so it is mainly a late cue |
| `exp_20261010_pose_reachability_ablation_v01` | Does pose improve movement prediction? (P2-07) | yes | completed on both full archives, clean commit (attempt 1 aborted by OOM before analysis) | **S1 not met** (direction change; one CI includes 0). **S2 met**, small (≈1 % lower displacement error at 1–2 s). **S3 not met** (pose area larger at 1.0 s on one match under a like-for-like estimator; 0.5 s saturated); a 5–6 % tighter region at 1.5–2 s is a post-hoc observation only |
| `exp_20261010_pose_coverage_v01` | Pose coverage / missingness / quality sensitivity (P1-07) | design in script docstring | completed on both full archives, clean commit | 98.3 % of *detected* player-frames have pose (strata 96–99.5 %); facing_v2 resolves 97.5 %; lower-body features usable in only ~65 % |

Re-running: each README names its command. Evidence runs refuse to start unless the
store holds the full verified pose archive for every match.
