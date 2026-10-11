# Architecture

Open-source Python and vanilla JavaScript only: FastAPI, DuckDB and ES modules served as
static files, with no Node.js and no build step ([ADR-0006](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0006-as-built-architecture.md)).
The as-built description is [spec 05](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/05_ARCHITECTURE.md).

```text
SkillCorner Open Data (pinned revision, hash-verified)
        │  scripts/download_data.py
        ▼
data/raw/<match_id>/          immutable source files (never committed)
        │  scripts/process_data.py
        ▼
data/processed/defensive_twin.duckdb   store contract v2 + source lineage
        │  scripts/materialize_features.py
        ▼
versioned derived tables (event windows, kinematics, pose features) + lineage catalog
        │  app/ (pure analytics + store queries)
        ▼
FastAPI (app/server.py, app/analytics_api.py)  →  web/ (ES modules: Insights, Studio, Lab)
```

## Folders

| Folder | Role |
|---|---|
| `app/` | Pure analytics (geometry, facing, reachability, interception, visual access, metrics) and the store-access and API layers |
| `scripts/` | Command-line pipeline: download, process, materialize, validate, reports, audits, live UI checks |
| `scripts/experiments/` | One runner per pre-registered experiment |
| `web/` | The static frontend; `web/readers/` holds SkillCorner's own viewer pages, byte-identical to upstream |
| `experiments/` | Immutable experiment records: pre-registration, run record, metrics |
| `tools/` | Quality gates used by CI |
| `tests/` | Unit, contract, integration, scientific and browser tests on synthetic fixtures |
| `docs/` | Specifications, ADRs and guides ([index](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/README.md)) |
| `delivery/` | Task register and execution record |

## Key decisions

| ADR | Decision |
|---|---|
| [0004](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0004-period-aware-playback-clock.md) | Keys are `(period, timestamp_ms)`; the UI uses a derived, monotonic playback clock |
| [0005](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0005-chirality-consensus-facing.md) | Torso facing from labelled left/right joints with a head check; unresolved when the signals disagree |
| [0006](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0006-as-built-architecture.md) | The as-built stack |
| [0007](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0007-versioned-derived-tables.md) | Versioned derived tables with a lineage catalog |

All ADRs: [ADR index](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/README.md).
The HTTP API is specified in [spec 23](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/23_API_CONTRACT.md).
