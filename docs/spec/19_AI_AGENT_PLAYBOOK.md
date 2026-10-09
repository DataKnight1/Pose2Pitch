# AI Agent Execution Playbook

This is the operational workflow for an AI agent implementing the specification.

## Task intake

For each task create a short plan containing:

```text
Goal
Files likely affected
Source/data dependencies
Competition constraints
Tests required
Expected output
```

If the task involves a metric, also name the metric version/experiment.

## Step 1 — Classify the task

- `DOCS`
- `DATA_INGEST`
- `SCHEMA`
- `SYNC`
- `POSE_GEOMETRY`
- `METRIC`
- `EXPERIMENT`
- `API`
- `UI`
- `REPRODUCIBILITY`

## Step 2 — Read minimum authoritative context

Always read `AGENTS.md`. Then read the relevant spec. For schema/metric work, inspect the official SkillCorner schema/helper before coding.

## Step 3 — Establish invariants

Example for orientation:

```text
- output null if facing sign is unresolved
- angles use documented wrap convention
- source joints must pass quality gate
- no pose interpolation hidden from caller
```

Turn invariants into tests before/with implementation.

## Step 4 — Implement smallest vertical slice

Prefer:

```text
source fixture -> pure function -> typed output -> unit test
```

before wiring full-match pipelines.

## Step 5 — Validate on synthetic edge cases

Required edge-case patterns:

- zero-length vector;
- angle near -180/180;
- missing one shoulder;
- missing all pose;
- high uncertainty;
- player substitution;
- period boundary;
- tracking exact vs interpolated timestamp.

## Step 6 — Validate on allowed real sample

Use official sample/full match locally. Do not add it to Git unless explicitly allowed and already part of the upstream public repository in a reusable form.

## Step 7 — Record provenance

For a data/experiment task, capture:

- command;
- Git SHA;
- data hash(es);
- config hash;
- output schema version;
- metric version.

## Step 8 — Update docs

Mapping:

```text
schema change     -> 06_DATA_CONTRACTS.md
pipeline change   -> 07_DATA_PIPELINE.md
pose formula      -> 08_POSE_ANALYTICS.md
DRS change        -> 09_DEFENSIVE_METRICS.md
experiment        -> experiment report + registry
UI semantics      -> 04_DASHBOARD_VISUAL_SPEC.md
architecture      -> ADR + 05_ARCHITECTURE.md
```

## Step 9 — Run quality gates

At minimum for code changes:

```bash
ruff check .
ruff format --check .
pytest
# type checker
# frontend lint/tests/build if web touched
```

Use repository scripts once implemented.

## Step 10 — Self-review

Ask:

- Did I use any data source not in the registry?
- Did I hide missingness?
- Did I change a metric without versioning it?
- Did I introduce target leakage?
- Can every new UI value be explained?
- Did I add a magic number not in config?
- Did I accidentally commit data/secrets?

## Agent stop conditions

Stop and request human decision when:

- competition rule interpretation is uncertain;
- a requested feature needs external football data/assets;
- metric target definition is ambiguous;
- source schema differs materially from docs;
- results contradict expected behavior and root cause is unknown;
- a destructive migration would invalidate existing experiment lineage.

## PR/report template

```text
Summary:
- ...

Source/competition impact:
- ...

Data/schema impact:
- ...

Metric/experiment impact:
- ...

Tests:
- ...

Risks/limitations:
- ...

Docs/ADR:
- ...
```
