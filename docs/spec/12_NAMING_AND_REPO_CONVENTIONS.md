# Naming and Repository Conventions

## Repository tree

```text
defensive-twin/
├── AGENTS.md
├── README.md
├── LICENSE.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── pyproject.toml
├── uv.lock
├── .python-version
├── .gitignore
├── .env.example
├── configs/
│   ├── base.yaml
│   ├── metrics/
│   └── experiments/
├── data/                       # gitignored except README
│   ├── raw/
│   ├── staged/
│   ├── interim/
│   ├── features/
│   └── analytics/
├── artifacts/                  # mostly gitignored
│   ├── manifests/
│   ├── reports/
│   └── experiments/
├── src/defensive_twin/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contracts/
│   └── fixtures/
├── experiments/
├── docs/
│   └── adr/
└── web/
```

## Python naming

- packages/modules/functions/variables: `snake_case`;
- classes: `PascalCase`;
- constants: `UPPER_SNAKE_CASE`;
- private helper: `_leading_underscore`;
- units in analytical column names where ambiguity exists: `_m`, `_mps`, `_deg`, `_rad`, `_ms`, `_cm`.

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

## TypeScript naming

- components/types: `PascalCase`;
- variables/functions: `camelCase`;
- constants: `UPPER_SNAKE_CASE` for truly global constants;
- component files: `SelectedPlayerPanel.tsx`;
- utilities: `angleUtils.ts`.

## Dataset filenames

Derived tables:

```text
{table_name}__schema-{schema_version}__metric-{metric_version}.parquet
```

Example:

```text
defensive_features__schema-1.0__metric-drs_v0_2.parquet
```

Partitions carry match/period rather than embedding every key into filenames.

## Configuration files

```text
configs/metrics/drs_v0_2.yaml
configs/experiments/exp_20260925_orientation_robustness_v01.yaml
```

Never use `latest.yaml` as the only reproducibility reference.

## Experiment naming

```text
exp_YYYYMMDD_<short-purpose>_vNN
```

## ADR naming

```text
NNNN-short-kebab-title.md
```

Examples:

```text
0001-canonical-25hz-clock.md
0002-facing-direction-disambiguation.md
0003-drs-core-components.md
```

## Git branches

Suggested:

```text
feat/<short-name>
fix/<short-name>
exp/<experiment-id>
docs/<short-name>
```

## Commit style

Conventional, imperative, scoped when useful:

```text
feat(metrics): add confidence-aware orientation score
fix(sync): preserve missing pose gaps
exp(drs): add tracking-only ablation
```

## Data column semantics

Do not reuse a column name with changed semantics. Add a new metric version or a new column. Schema evolution must be explicit.
