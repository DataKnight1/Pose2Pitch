# ADR-0007: Versioned derived tables in the processed store with a lineage catalog

- Status: Accepted
- Date: 2026-10-10
- Owners: Defensive Twin maintainers

## Context

Specs 02, 06, 07 (stages 10–11) and 12 require versioned, materialized analytical tables
with lineage. Before this ADR every feature was recomputed per request or per experiment
(P0-01 architecture audit, row "06 Data contracts", in Git history). The as-built stack is DuckDB plus
FastAPI (ADR-0006). There is no Parquet lake and no orchestrator.

## Decision

- Derived tables live in the processed DuckDB store, next to the source tables:
  `event_window`, `player_kinematics_10hz` and `pose_features_25hz` (`app/derived_store.py`,
  schema `derived_v1`).
- Each row carries `match_id`, `metric_version` and `pipeline_version`. The other
  lineage fields of spec 02 are held once per (table, match, version) in the catalog
  `derived_tables`, not repeated on millions of rows. Those fields are the source revision,
  verified source hashes, parameters, code commit plus dirty flag, row count and generation time.
- An input fingerprint (source-file SHA-256s for the roles a table reads, plus
  parameters and versions) makes materialization idempotent. With unchanged inputs a run
  reports `up_to_date`. With changed inputs a run fails with `VersionConflict` unless
  `--replace` is given. A changed definition must bump the metric version. Versions
  coexist and are never overwritten by one another.
- Each write is one transaction. Reprocessing a match's source tables drops its derived
  rows, so derived data cannot outlive its inputs.
- Parquet is an export format: `{table}__schema-{v}__metric-{mv}/match_id={id}/data.parquet`
  with a `_lineage.json` sidecar (spec 12 naming). It is not the system of record.
- `pose_features_25hz` reads pose only. Velocity-relative pose features need the
  10 Hz → 25 Hz rate conversion and are computed where tracking is joined explicitly
  (`app/anchors.py`), never in this table.

## Alternatives considered

- A Parquet-first lake (spec 05). Rejected for now: a second storage layer and its
  consistency rules, with no consumer that needs it. The export covers interchange.
- Lineage columns on every row. Rejected: redundant, and they can disagree with the
  catalog. Integrity checks enforce that every (match, version) group has exactly one
  catalog row.
- Recomputing on request (status quo). Rejected for reproducibility. Analyses could not
  cite a stored, versioned artefact.

## Consequences

- `scripts/materialize_features.py` is a pipeline step after `process_data.py`.
- `validate_data.py` checks the catalog against the table counts, key uniqueness, orphan
  groups and pose-specific nulls. `/api/provenance` lists the catalog.
- Angles are stored in degrees with explicit `_deg` suffixes, matching the code base,
  instead of the radians suggested in spec 06.
- Full-pose materialization runs at an estimated ~0.22 ms per observation in Python
  (spec 26). That is acceptable offline. Vectorization is deferred until it is needed.

## Evidence

`tests/test_derived_store.py` covers lineage, idempotence, conflicts, coexisting versions,
equality with the Python reference, rollback, cleanup on reprocess, export, CLI,
validator and provenance. A real-store run is recorded in `delivery/EXECUTION_RECORD.md` (P5-01).

## Competition impact

None on data eligibility. Inputs are only the verified SkillCorner sources already in
the store. Derived files stay under `data/processed/`, which Git ignores.
