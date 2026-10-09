# ADR-0003: Separate DRS-core from Context-Enriched Scores

- **Status:** Proposed
- **Date:** 2026-09-11

## Context

Dynamic events expose pressure and other contextual variables. Including them in a composite score and then evaluating that score against the same variables would create leakage.

## Decision

`DRS-core` uses tracking + pose only. Any score that includes dynamic-event context is named `DRS-context` and is excluded from evaluations where the outcome reuses those same context fields.

## Consequences

The UI may show both variants but must identify them clearly. Headline “pose adds value” experiments use DRS-core or raw pose features against independently defined outcomes.
