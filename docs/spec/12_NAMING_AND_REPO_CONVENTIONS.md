# Naming and Repository Conventions

The repository as built. The original plan (a `src/` package, `configs/*.yaml`,
`uv.lock` and a TypeScript frontend) is recorded in
[ADR-0006](adr/0006-as-built-architecture.md).

## Repository tree

```text
Pose2Pitch/
├── AGENTS.md                 mandatory agent and contributor rules
├── README.md                 product overview, quick start, navigation
├── CONTRIBUTING.md, CODE_OF_CONDUCT.md, LICENSE.md (MIT)
├── RUN_DEFENSIVE_TWIN.bat    Windows one-click setup and launch
├── requirements.txt          pinned runtime dependencies
├── requirements-dev.txt      pinned development dependencies (Playwright, ruff)
├── ruff.toml
├── .github/workflows/        ci.yml (every PR), full-data.yml (manual)
├── config/                   settings.json; visual_assets.json (optional presentation mapping)
├── app/                      Python package: analytics, store access, API (spec 05)
├── web/                      static frontend: index.html, css/, js/ (+ vendor/), readers/, assets/
├── scripts/                  pipeline, audit and verification command lines; experiments/ runners
├── tools/                    CI gates: repo_hygiene, release_check, task_register, check_docs
├── tests/                    pytest suite; fixtures/ (official-format synthetic data)
├── data/                     raw/, processed/, cache/ (gitignored except .gitkeep and README)
├── logs/                     run logs (gitignored except .gitkeep)
├── experiments/              immutable experiment records (spec 11) + registry
├── artifacts/                generated evidence: audit/, manifests/, reports/, ui/ (artifacts/README.md)
├── delivery/                 tasks.json (live backlog), EXECUTION_RECORD.md, README.md
└── docs/                     README.md (index), IMPLEMENTATION_STATUS.md, spec/ (+ adr/),
                              product/, data/, architecture/, research/, development/, release/, archive/
```

Placement rules:

- **New analytics** goes in `app/`, as a pure module where possible (spec 05 layers).
- **New command lines** go in `scripts/`, and experiment runners in
  `scripts/experiments/`.
- **New documents** go in the matching `docs/` section, or in `docs/spec/` when
  normative. Link each one from `docs/README.md`.
- **Generated outputs** are committed only when they are cited as evidence (in
  `artifacts/` or `experiments/`). Anything regenerable and uncited stays local.

## Python naming

- packages, modules, functions and variables: `snake_case`;
- classes: `PascalCase`;
- constants: `UPPER_SNAKE_CASE`, including version labels (`KINEMATICS_VERSION = "kinematics_v1"`);
- private helpers: `_leading_underscore`;
- units in analytical column names where ambiguity exists: `_m`, `_mps`, `_deg`,
  `_rad`, `_ms`, `_cm`.

Good:

```text
angle_to_ball_deg
orientation_confidence
left_knee_angle_deg
timestamp_ms
```

Bad:

```text
angle
score2
data_new
final_final
playerPosition
```

## JavaScript naming

- functions and variables: `camelCase`; classes: `PascalCase`;
- constants: `UPPER_SNAKE_CASE` for true module-level constants;
- files: `kebab-case.js` ES modules (`studio-pitch.js`, `pose-buffer.js`);
- no build step: imports use relative paths with the `.js` extension.

## Derived tables and exports

- Derived tables in the store are named for their content and rate
  (`player_kinematics_10hz`, `pose_features_25hz`, `event_window`). Their versions
  live in the lineage catalog (`derived_tables`), not in the table name (ADR-0007).
- The optional Parquet export uses one directory per dataset version, partitioned by
  match, with a `_lineage.json` sidecar. Do not embed every key in a filename:

  ```text
  {table_name}__schema-{schema_version}__metric-{metric_version}/match_id={id}/data.parquet
  ```

## Configuration

All configuration lives in `config/settings.json` (spec 24). A research parameter
that affects results carries its model version and its provenance next to it. An
experiment's exact parameters are frozen in its `params.json`; there is no
`latest` configuration to reproduce from.

## Version labels

`<name>_v<N>` for metrics, models and contracts (`facing_v2`, `drs_v0_3`,
`reach_xy_v1`, `episode_v1`). Do not reuse a label with changed semantics; add a new
version.

## Experiment naming

```text
exp_YYYYMMDD_<short-purpose>_vNN
```

## ADR naming

```text
NNNN-short-kebab-title.md      e.g. 0004-period-aware-playback-clock.md
```

## Git branches and commits

- Branches: `feat/<short-name>`, `fix/<short-name>`, `exp/<experiment-id>`,
  `docs/<short-name>`. Agent sessions use their assigned `claude/<name>` branch.
- Commits: one validated change each, with an imperative subject naming the task or
  experiment where relevant. For example:
  `P5-01: versioned derived tables with a lineage catalog`, or
  `exp_20261010_pose_coverage_v01: evidence run on both full archives (P1-07)`.

## Data column semantics

Do not reuse a column name with changed semantics. Add a new metric version or a new
column. Schema evolution must be explicit.
