# ADR-0009: Analyze Defensive Twin snapshots on demand

- Status: Accepted
- Date: 2026-12-07

## Context

Posture, directional reach and visual access change with the selected player,
clock, target and horizon. Dense player-by-cell storage would multiply all of
those dimensions and make exploratory model versions costly to reproduce.

## Decision

Retain FastAPI, DuckDB, Python and the existing ES module/Three.js application.
Compose bounded snapshots over the existing typed tracking and retained source
pose. Use NumPy for directional grids and expose the raw components, not just
aggregates. Calculate team pose scores with explicit partial coverage and a
tracking fallback for uncovered individuals. Compare models on the same roster.
Keep experiment model files and immutable result records independent of the
application store, with the training split exposed when applying an empirical
model.

## Consequences

Existing databases stay usable without precomputing or migrating dense grids.
Snapshot bounds and client-side cancellation limit stale work during scrubbing.
Readiness and spatial-control scores carry hypothesis-driven lineage. Vision
and tactical vulnerability remain model overlays. No new football data is
required.

## Evidence

See [spec 33](../33_DEFENSIVE_TWIN.md) and its associated tests and delivery tasks.
