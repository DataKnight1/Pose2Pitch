# ADR-0001: Use a 25 Hz Canonical Analysis Clock

- **Status:** Proposed
- **Date:** 2026-09-11

## Context

SkillCorner XY tracking is documented at 10 Hz and Body Pose at 25 Hz. Their frame identifiers are not interchangeable, although a documented mapping exists.

## Decision

Use `(match_id, period, timestamp_ms)` as the canonical synchronization key and materialize player analytics at 25 Hz. Interpolate XY tracking only within a bounded gap; preserve both tracking source frames and interpolation flags.

## Alternatives considered

- Downsample pose to 10 Hz: simpler but discards pose temporal detail.
- Maintain asynchronous sources in UI: pushes complexity and correctness risk to every consumer.

## Consequences

Higher storage than 10 Hz, but one coherent timeline for pose visualisation and analytics. Requires strict missingness/provenance handling.

## Competition impact

No additional data is introduced; transformation uses only allowed SkillCorner sources.
