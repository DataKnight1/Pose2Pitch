# ADR-0002: Resolve Body Facing Conservatively

- **Status:** Proposed
- **Date:** 2026-09-11

## Context

Shoulder/hip lateral axes define body orientation but a perpendicular vector has a 180° ambiguity.

## Decision

Resolve the sign using reliable head/nose geometry first, then high-speed movement direction, then temporal continuity. If evidence is insufficient, return an ambiguous/null facing direction rather than guessing.

## Consequences

Coverage is lower than an always-filled orientation, but analytical honesty and robustness improve. UI must handle unknown orientation.
