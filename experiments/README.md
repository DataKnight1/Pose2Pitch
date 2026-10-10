# Experiment store

Research experiments are separate from application runtime data. Each experiment is
an immutable directory named by its id. Never overwrite a completed experiment: fix
a defect with an erratum and a new `_vNN`, and keep the superseded run.

```text
experiments/
  registry.md          index of every experiment: question, pre-registration, status, result
  TEMPLATE.md          README template for a new experiment
  exp_YYYYMMDD_<slug>_vNN/
    README.md          pre-registration (committed before evidence data), run log, results, limitations
    run.json           status, command, seed, config hash, git commit + dirty flag, timestamps
    params.json        the pre-registered parameters
    data_manifest.json input file hashes and lineage
    environment.json   Python and package versions
    metrics.json       results; `not_evidence: true` marks a smoke run
    smoke/             optional pipeline check on partial data (never evidence)
    posthoc/           optional exploratory analyses after the confirmatory result
    <arm>/             optional pre-registered arm with its own run files (e.g. pose_arm/)
```

`app/experiment.py::ExperimentRun` writes the JSON files, and
`app/experiment.py::load_evidence_run` decides whether a run may be cited.
Contract: `docs/spec/11_EXPERIMENT_STORE.md`. Procedure:
`docs/development/AGENT_WORKFLOW.md` §4. Claim wording:
`docs/spec/27_ANALYTICAL_REPORTING.md`.
