# Architecture Decision Records

Use ADRs for decisions that materially affect architecture, data semantics, synchronization, metrics or reproducibility.

## Filename

```text
NNNN-short-kebab-title.md
```

## Template

```markdown
# ADR-NNNN: Title

- Status: Proposed | Accepted | Superseded
- Date: YYYY-MM-DD
- Owners: ...

## Context

What problem/constraint caused this decision?

## Decision

What is being decided?

## Alternatives considered

- A
- B

## Consequences

Positive, negative and migration implications.

## Evidence

Source documents, experiment IDs, benchmarks.

## Competition impact

Does this affect data eligibility, reproducibility or open-source requirements?
```

## Index

| ADR | Title | Status |
|---|---|---|
| 0001 | Canonical 25 Hz clock | Proposed |
| 0002 | Facing direction disambiguation | Proposed (resolver superseded by 0005) |
| 0003 | DRS core/context separation | Proposed |
| 0004 | Period-aware keys and derived playback clock | Accepted |
| 0005 | Chirality-consensus facing resolver (facing_v2) | Accepted (experimental) |
| 0006 | As-built architecture (vanilla JS + DuckDB) | Accepted |
| 0007 | Versioned derived tables with a lineage catalog | Accepted |

## Initial ADR queue

1. `0001-canonical-25hz-clock.md`
2. `0002-facing-direction-disambiguation.md`
3. `0003-pose-quality-policy.md`
4. `0004-drs-core-components.md`
5. `0005-dashboard-storage-api-boundary.md`
