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

Tests use synthetic fixtures that mirror the official schema
(`tests/fixtures/skillcorner_like.py`). Real data, including the official pose
sample, is used only locally and never committed.

Test:

```text
raw-like fixture -> ingest -> synchronize -> features -> API
```

### End-to-end UI

Python Playwright (no Node). Browser tests run in CI on the synthetic fixture
(`tests/test_ux_browser.py`, `test_playback_browser.py`, `test_workspace.py`, …).
With a processed store and a running server, the `scripts/verify_*.py` checks
exercise the real data and write their reports to `artifacts/ui/`. They cover:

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

Before tagging a competition release, all of these must pass:

```text
python -m pytest -q                       unit, contract, integration, scientific and browser tests
ruff check .                              lint
python tools/repo_hygiene.py              no data, large files or secrets tracked
python tools/release_check.py             clean tree and history, licence, pinned requirements
python tools/task_register.py check       register consistent; evidence present
python tools/check_docs.py                links, path references, docs structure
python scripts/validate_data.py           strict store validation (full pose)
python scripts/verify_ux.py --url …       live product check on the processed store
clean-room reproduction                   spec 15 sequence from a fresh clone
competition compliance                    spec 01 gate, spec 20 checklist
```

There is no type-check or frontend build step (ADR-0006). A known failure requires
an explicit waiver documented in an ADR; avoid waivers for analytical correctness.
