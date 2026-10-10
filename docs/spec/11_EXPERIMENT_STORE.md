# Experiment Store Specification

## Goals

The experiment store makes every analytical claim reproducible and prevents notebook
drift. It holds the pre-registration, parameters, environment, input lineage and
results of every run as small, portable files in Git. Raw competition data never
enters it.

## Experiment ID

```text
exp_YYYYMMDD_<slug>_vNN          e.g. exp_20261010_reachability_xy_baseline_v02
```

`app/experiment.py` enforces this pattern (`ID_PATTERN`). IDs are immutable. A run
with changed inputs, code defects or parameters gets a new `_vNN`. The superseded
version stays, with an erratum in its README.

## Directory contract (as built)

Records live directly under `experiments/`; there is no `runs/` level.

```text
experiments/
  README.md                 how the store works (this contract, briefly)
  TEMPLATE.md               README template for a new experiment
  registry.md               human-readable index: question, pre-registration, status, result
  <experiment_id>/
    README.md               pre-registration (written before evidence data), run log, results, limitations
    run.json                status, error, command, seed, config_sha256, git_commit + dirty_worktree at start,
                            git_state_at_exit, start/finish timestamps
    params.json             the pre-registered configuration
    data_manifest.json      input files with SHA-256 and lineage from the processed store (source_files)
    environment.json        Python, platform and package versions
    metrics.json            results, sample counts, split definition; `not_evidence: true` for smoke runs
    smoke/                  optional: pipeline check on partial data (official sample); never evidence
    posthoc/                optional: exploratory analyses run after the confirmatory result, labelled as such
    <arm>/                  optional: a pre-registered arm with its own run files (e.g. pose_arm/)
```

`ExperimentRun` writes `run.json`, `params.json`, `environment.json`,
`data_manifest.json` (when inputs were recorded) and `metrics.json` (only for a
completed run). The README is written by the author.

The committed records (2026-10-10):

| Record | Contents beyond the standard files |
|---|---|
| `exp_20261010_reachability_xy_baseline_v01` | superseded (loader defect); erratum in its README |
| `exp_20261010_reachability_xy_baseline_v02` | — |
| `exp_20261010_pass_choice_xy_v01` | `pose_arm/` (with `smoke/` and `posthoc/offset_*.json`) |
| `exp_20261010_pose_reachability_ablation_v01` | `smoke/`, `posthoc/tightness_like_for_like.json` |
| `exp_20261010_pose_coverage_v01` | `smoke/` |

JSON replaces the originally planned `params.yaml` and `environment.txt`, to avoid a
YAML dependency. The planned DuckDB machine index and optional MLflow were not built:
`/api/provenance` lists every record from the files themselves (ADR-0006).

## What counts as evidence

A run is citable evidence only when all of these hold:

- `run.json` has `status: completed`;
- `run.json` has `dirty_worktree: false` (the run started from a clean commit);
- `metrics.json` exists and is not `not_evidence`;
- the experiment README is not marked `SUPERSEDED`.

`app/experiment.py::load_evidence_run` implements this rule for the product surfaces
(Insights, Match Studio, reports). Evidence runs refuse a store without the full
verified pose archives.

## Provenance fields

Every run records:

- the Git commit SHA and dirty-worktree flag at start and at exit;
- input file SHA-256 values and match IDs;
- feature schema and metric versions (in `params.json`);
- random seed(s), the config hash and the command invocation;
- start and end timestamps;
- the Python and package versions.

## Artifact policy

Commit:

- the experiment README;
- params, the manifest and the environment;
- compact metrics;
- small final figures, if an experiment needs them.

Do not commit:

- raw SkillCorner data or processed stores;
- full materialized feature tables, model files or caches;
- personal paths or secrets.

Larger generated evidence outside experiments belongs in `artifacts/`
(`artifacts/README.md`).

## Promotion protocol

An experimental metric becomes dashboard-default only after:

1. the experiment report is complete;
2. validation tests pass;
3. limitations are documented;
4. a metric version is created;
5. an ADR records the rationale;
6. the UI label accurately describes the metric.
