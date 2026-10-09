# Experiment Store Specification

## Goals

The experiment store makes every analytical claim reproducible and prevents “notebook drift”. It stores metadata, parameters, metrics and small artifacts while keeping raw competition data out of Git.

## Experiment ID

Pattern:

```text
exp_YYYYMMDD_<slug>_vNN
```

Example:

```text
exp_20260925_orientation_robustness_v01
```

IDs are immutable. Reruns with changed inputs/config produce a new version or run ID.

## Directory contract

```text
experiments/
  README.md
  TEMPLATE.md
  registry.md              # human-readable index
  exp_20260925_orientation_robustness_v01/
    README.md              # experiment report
    params.yaml            # small, commit-safe
    metrics.json           # scalar/summary metrics
    environment.txt        # tool/runtime versions
    data_manifest.json     # hashes + match IDs, no raw data
    artifacts/             # small plots/tables only
```

Large artifacts belong under gitignored `artifacts/experiments/` and are referenced by hash/path.

## Machine index

Use a local DuckDB file:

```text
artifacts/experiments/experiments.duckdb
```

Tables:

### `experiment_run`

```text
experiment_id
run_id
started_at_utc
finished_at_utc
status
git_commit
pipeline_version
metric_version
python_version
notes
```

### `experiment_param`

```text
experiment_id
run_id
param_name
param_value_json
```

### `experiment_metric`

```text
experiment_id
run_id
metric_name
metric_value
unit
split
```

### `experiment_artifact`

```text
experiment_id
run_id
artifact_role
relative_path
sha256
```

## Optional MLflow

MLflow may be used in local-file mode for convenience, but it **must not be required** to understand or reproduce competition results. Canonical experiment reports and scalar metrics remain in portable files/registry.

## Provenance fields

Every run records:

- Git commit SHA;
- dirty-worktree flag;
- input file SHA-256 values;
- match IDs;
- feature schema version;
- metric version;
- random seed(s);
- dependency lockfile hash;
- command invocation;
- start/end timestamps.

## Artifact policy

Commit:

- experiment markdown report;
- params;
- compact metrics;
- small final figures used in analysis.

Do not commit:

- raw SkillCorner data;
- full materialized feature tables;
- massive model files;
- caches;
- personal paths/secrets.

## Promotion protocol

An experimental metric becomes dashboard-default only after:

1. experiment report complete;
2. validation tests pass;
3. limitations documented;
4. metric version created;
5. ADR records rationale;
6. UI label accurately describes the metric.
