# Experiment store

Research experiments are separate from application runtime data. Never overwrite a completed experiment directory.

## ID convention

```text
exp_YYYYMMDD_<slug>_vNN
```

Example:

```text
experiments/runs/exp_20261002_pose_vs_xy_orientation_v01/
```

Each run should contain:

```text
README.md          hypothesis, design, interpretation
params.json        immutable parameters
metrics.json       machine-readable output metrics
data_manifest.json source match IDs, hashes, filters
artifacts/         figures/tables allowed by the experiment
```

For competition evidence, record the Git commit SHA, processed database fingerprint, DRS version, matches used, eligibility filters, missingness criteria and uncertainty thresholds. See `docs/spec/10_EXPERIMENTATION.md` and `docs/spec/11_EXPERIMENT_STORE.md`.
