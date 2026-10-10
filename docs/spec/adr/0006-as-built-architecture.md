# ADR-0006: As-Built Architecture (vanilla JavaScript + DuckDB)

- **Status:** Accepted
- **Date:** 2026-10-10
- **Supersedes:** the original technical design in specs 05, 07, 12, 13, 15 and 24
  (September 2026)

## Context

`05_ARCHITECTURE.md` and `15_REPRODUCIBILITY.md` described a React/TypeScript frontend,
a `src/defensive_twin` package, a Parquet feature store and `uv`/`pnpm` lockfiles.
The shipped application uses FastAPI, a single DuckDB store, flat `app/` modules and
vanilla ES-module JavaScript with vendored Three.js. AGENTS.md rule 9 requires that
the public application work without Node/npm.

## Decision

The as-built architecture is authoritative. React/`pnpm` are not adopted (they would
violate rule 9). DuckDB tables replace the Parquet feature store until a measured
performance need exists (`26_PERFORMANCE_BUDGET.md`: profile before adding
infrastructure). Pure analytical modules live in `app/` (`sync.py`,
`pitch_geometry.py`, `orientation.py`, …) and are imported by scripts, services and
experiments. Python dependencies stay pinned in `requirements*.txt`.

## Consequences

New work follows the as-built layout. Browser tests use Python Playwright, not Node.
On 2026-10-10 the repository consolidation rewrote specs 05, 07, 11, 12, 13, 14, 15,
24, 25 and 26 to describe the system as built. The superseded design is summarized
below so that the decision stays understandable. The full original text is in Git
history (any commit up to `549a634`).

## Superseded design (for the record)

| Area | Original plan (Sept 2026) | As built |
|---|---|---|
| Frontend | React + TypeScript (strict), components such as `Pitch.tsx`, `PoseSkeleton.tsx`, `CameraController.tsx`; `pnpm` lockfile and build | vanilla ES modules served as static files; vendored Three.js; no build step |
| Backend layout | `src/defensive_twin/{config,data,sync,geometry,features,metrics,experiments,storage,api}` package | flat `app/` modules in three layers (spec 05) plus `scripts/` command lines |
| Storage | Parquet layers `raw → staged → interim → features → analytics`, DuckDB as an index; files named `{table}__schema-…__metric-….parquet` | one DuckDB store with versioned derived tables and a lineage catalog (ADR-0007); that Parquet naming survives as the optional export format |
| Synchronization | materialized `player_frame_25hz` with interpolated XY (ADR-0001) | `(period, timestamp_ms)` keys and a playback clock (ADR-0004); pose joined to tracking by timestamp where needed |
| Environment | `pyproject.toml`, `uv.lock`, `.python-version`, `.env.example`; `uv run defensive-twin …` | pinned `requirements*.txt`; `python scripts/<step>.py`; no environment variables required |
| Configuration | `configs/base.yaml`, `configs/metrics/*.yaml`, `configs/experiments/*.yaml`, validated by Pydantic | `config/settings.json`; experiment parameters in each run's `params.json` |
| Quality tooling | ruff, mypy/pyright, Pydantic response models, frontend lint/test/build | ruff, pytest (unit, contract, integration, Playwright browser tests), repository, release, register and documentation checks |
| Experiment index | `experiments/runs/<id>/`, `params.yaml`, `environment.txt`, `artifacts/experiments/experiments.duckdb`, optional MLflow | `experiments/<id>/` JSON records (spec 11); `/api/provenance` lists them |

## Competition impact

Keeps the submission runnable with open-source Python only.
