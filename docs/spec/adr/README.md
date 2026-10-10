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
| 0001 | Canonical 25 Hz clock | Proposed. Its key `(match_id, period, timestamp_ms)` was adopted (refined by 0004); the materialized 25 Hz table was not built (0006, spec 07 stage 5) |
| 0002 | Facing direction disambiguation | Proposed (resolver superseded by 0005) |
| 0003 | DRS core/context separation | Proposed. DRS v0.3 names its core variant (spec 09) |
| 0004 | Period-aware keys and derived playback clock | Accepted |
| 0005 | Chirality-consensus facing resolver (facing_v2) | Accepted (experimental) |
| 0006 | As-built architecture (vanilla JS + DuckDB); records the superseded original design | Accepted |
| 0007 | Versioned derived tables with a lineage catalog | Accepted |

ADRs are decision records: their body is not rewritten when the decision is superseded.
Instead, a later ADR supersedes it, and this index notes how far the decision was
realized. Pre-2026-10-10 ADRs cite AGENTS.md rules by their former numbers; the
mapping is at the end of `AGENTS.md`.
