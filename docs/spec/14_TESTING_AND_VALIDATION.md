# Testing and Validation Strategy

## Test pyramid

### Unit

Geometry, parsing, scoring, quality rules.

Mandatory examples:

- joint angle known triangles;
- angle wrapping around ±180°;
- target-bearing calculation;
- facing-direction sign resolution;
- DRS weighting sums and null propagation;
- uncertainty weighting monotonicity.

### Contract tests

Validate source and derived schemas:

- known joint set;
- required columns/types;
- key uniqueness;
- unit/range sanity;
- schema version.

### Integration

Use the small pose sample from SkillCorner where licensing/redistribution permits in local tests, or generate synthetic fixtures mirroring the schema.

Test:

```text
raw-like fixture -> ingest -> synchronize -> features -> API
```

### End-to-end UI

Playwright:

- load match;
- seek timestamp;
- select player;
- verify missing-pose state;
- switch 3D/2D/POV;
- click event to seek;
- inspect metric version.

## Data validation gates

Per match report:

- row counts by source;
- player coverage;
- pose coverage;
- joint uncertainty summary;
- duplicate keys;
- timestamp monotonicity;
- interpolation rate;
- missingness by player/period;
- extreme speed/acceleration rates;
- orientation flip rate.

## Synchronization acceptance

Create deterministic synthetic clocks for 10 Hz and 25 Hz and test:

- exact alignments;
- bracketing interpolation;
- period boundary;
- missing tracking observation;
- missing pose;
- substitution boundary.

## Metric validation

For each metric version:

1. range check;
2. invariance checks where expected;
3. sensitivity checks;
4. missingness policy;
5. qualitative event examples;
6. comparison to previous version.

## Visual validation

Automated screenshots can detect layout regressions, but should not certify analytical correctness. At least one manual review checks that:

- skeleton joints map to expected body structure;
- player/ball positions remain on pitch;
- orientation vectors agree with pose geometry;
- missing pose is visually honest.

## Release gate

Before tagging a competition release:

```text
ruff/format      PASS
typecheck        PASS
unit tests       PASS
contract tests   PASS
integration      PASS
frontend tests   PASS
build            PASS
repro smoke test PASS
competition      PASS
```

A known failure requires an explicit waiver documented in an ADR; avoid waivers for analytical correctness.
