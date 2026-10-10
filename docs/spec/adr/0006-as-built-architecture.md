# ADR-0006: As-Built Architecture (vanilla JavaScript + DuckDB)

- **Status:** Accepted
- **Date:** 2026-10-10

## Context

`05_ARCHITECTURE.md` and `15_REPRODUCIBILITY.md` describe a React/TypeScript frontend,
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

Spec 05's module tree and spec 15's frontend lockfile are historical; new work
follows the as-built layout. Browser tests use Python Playwright, not Node.

## Competition impact

Keeps the submission runnable with open-source Python only.
