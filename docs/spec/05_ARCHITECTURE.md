# Technical Architecture

> **As-built note (2026-10-10):** the shipped architecture is FastAPI + DuckDB + vanilla ES-module JavaScript without Node/npm (AGENTS.md rule 9). Where this document describes React, Parquet, `uv` or `pnpm`, ADR-0006 supersedes it.


## Architectural style

A local-first analytics pipeline materializes versioned columnar datasets. A small FastAPI service serves bounded windows to a React/Three.js dashboard. Heavy geometry is computed offline; the UI performs presentation and lightweight selection/filtering only.

```mermaid
flowchart LR
  A[SkillCorner raw files] --> B[Streaming ingestion]
  B --> C[Validated canonical tables]
  C --> D[25 Hz synchronization]
  D --> E[Pose feature engine]
  D --> F[Tracking feature engine]
  E --> G[Defensive context engine]
  F --> G
  C --> H[Dynamic events / phases]
  H --> G
  G --> I[Parquet feature store]
  I --> J[DuckDB analytical index]
  J --> K[FastAPI]
  K --> L[React UI]
  L --> M[Three.js digital twin]
```

## Backend modules

```text
src/defensive_twin/
  config/
  data/
    download.py
    ingest_match.py
    ingest_tracking.py
    ingest_pose.py
    ingest_events.py
    schemas.py
  sync/
    clock.py
    resample.py
  geometry/
    vectors.py
    angles.py
    orientation.py
  features/
    tracking.py
    pose.py
    defensive.py
    quality.py
  metrics/
    drs.py
    pressure.py
  experiments/
    runner.py
    registry.py
  storage/
    parquet.py
    duckdb.py
  api/
    app.py
    routes/
```

## Frontend modules

```text
web/src/
  app/
  api/
  components/
    match/
    player/
    pose/
    metrics/
    charts/
  three/
    Pitch.tsx
    PlayerMarker.tsx
    PoseSkeleton.tsx
    OrientationVectors.tsx
    CameraController.tsx
  state/
  types/
  utils/
```

## Storage layers

1. `raw/` — immutable competition files, gitignored.
2. `staged/` — schema-normalized source tables.
3. `interim/` — synchronized 25 Hz player/ball frames.
4. `features/` — pose/tracking/defensive features.
5. `analytics/` — event windows and UI-ready tables.
6. `experiments/` — metadata/artifacts; raw experiment DB gitignored.

## Why Parquet + DuckDB

- large source files;
- efficient column pruning;
- reproducible local analytics;
- no database server;
- easy time-window queries;
- open-source and portable.

## API boundaries

Suggested endpoints:

```text
GET /health
GET /matches
GET /matches/{match_id}
GET /matches/{match_id}/players
GET /matches/{match_id}/frame?timestamp_ms=...
GET /matches/{match_id}/window?start_ms=...&end_ms=...
GET /matches/{match_id}/events
GET /matches/{match_id}/events/{event_id}/window
GET /matches/{match_id}/players/{player_id}/metrics?start_ms=...&end_ms=...
```

All responses include `schema_version`. Metric endpoints include `metric_version`.

## Versioning

- pipeline schema: semantic integer/semver, e.g. `1.0`;
- metric: independent, e.g. `drs_v0_2`;
- experiment: `exp_YYYYMMDD_slug_vNN`;
- frontend/API contract generated from OpenAPI or validated against shared schemas.
