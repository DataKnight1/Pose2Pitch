# Experiment registry

Human-readable index (`docs/spec/11_EXPERIMENT_STORE.md`). Machine-readable records
are each folder's `run.json`, `params.json`, `data_manifest.json`, `environment.json`
and `metrics.json`; `/api/provenance` lists them. "Pre-registered" means the README's
hypotheses and success criteria were committed before results existed.

| ID | Question | Pre-registered | Status | Result |
|---|---|---|---|---|
| `exp_20261010_reachability_xy_baseline_v01` | XY movement baseline | yes | **superseded** (NULL-as-zero loader defect, see erratum) | do not cite |
| `exp_20261010_reachability_xy_baseline_v02` | XY movement baseline (P2-02) | yes (copied unchanged from v01) | completed, clean commit | E1–E3 met; disk miscalibrated across horizons; fast players under-covered |
| `exp_20261010_pass_choice_xy_v01` | XY pass-target choice (P3-06 XY arm) | yes | completed, clean commit | C1, C2 met: CL top-1 0.329 / 0.318 vs nearest 0.256 / 0.260 (held-out); pose arm blocked |
| `exp_20261010_pose_reachability_ablation_v01` | Does pose improve movement prediction? (P2-07) | yes | **blocked** on full pose archives; `smoke/` = pipeline check, `not_evidence` | none |
| `exp_20261010_pose_coverage_v01` | Pose coverage / missingness / quality sensitivity (P1-07) | design in script docstring | **blocked**; `smoke/` = official sample only, `not_evidence` | none |

Re-running: each README names its command. Evidence runs refuse to start unless the
store holds the full verified pose archive for every match.
