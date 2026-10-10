# Engineering Standards

The standards the codebase follows as built (ADR-0006). The originally planned
mypy/pyright, Pydantic models, Polars and TypeScript strict mode were not adopted.

## Python

- Python 3.11 or newer: NumPy 2.3 requires it, and CI runs 3.13.
- `ruff` (pinned in `requirements-dev.txt`, configured in `ruff.toml`) formats and lints.
  CI runs `ruff format --check .` and `ruff check .`. Lines are at most 120 columns
  (E501). Formatting-only commits are listed in `.git-blame-ignore-revs`
  (`git config blame.ignoreRevsFile .git-blame-ignore-revs`).
- Every module, class and function has a docstring, private and nested helpers
  included. The docstring opens with a one-line summary and follows the Google
  convention (`Args:`, `Returns:`, `Raises:` where they add information). ruff's
  pydocstyle rules (D) check public names; `tests/test_code_documentation.py` checks
  all the rest. Pytest `test_*` functions are exempt: their names state the behaviour.
- Every function signature outside `tests/` is annotated (ruff ANN). `Any` is accepted
  for JSON documents and untyped provider payloads. Store functions take a
  `duckdb.DuckDBPyConnection`. FastAPI JSON routes declare `response_model=None`, so a
  return annotation documents the route without adding Pydantic validation (the
  response schemas are in spec 23). Test functions and fixtures follow pytest practice
  and are not annotated. No static type checker (mypy, pyright) is enforced.
- `dataclasses` for parameter sets (`MotionParams`, `PoseParams`, `FacingPolicy`, …).
- DuckDB SQL and NumPy for large frame data. Stream JSONL input and never load a full
  pose match into Python objects.
- Every dependency is pinned with `==` (`tools/release_check.py` enforces this).

## Functional boundaries

Pure geometry and model functions are side-effect free and live in the pure layer of
`app/` (spec 05), for example:

```python
angular_difference_deg(...)   # orientation.py
resolve_facing(...)           # orientation.py, facing_v2
arrival_time_xy(...)          # reachability.py
causal_velocity(...)          # kinematics.py
```

I/O (DuckDB queries, files, HTTP) is separated from them. Store-access modules call
pure functions, and pure functions never import store-access modules.

## Configuration

There are no analytical magic numbers in UI code. A parameter that affects results
lives in `config/settings.json` with its model version and provenance, or in a
versioned module constant. If a number materially affects results, it must be
experiment-traceable (`params.json`).

## Logging

Scripts log through `scripts/common.py` to the console and `logs/`. Include the
match id, stage and versions where relevant. Do not log secrets or full raw records.

## Error handling

Differentiate:

- source missing;
- source schema invalid;
- data quality failure;
- processing failure;
- metric unavailable due to quality;
- API validation error.

Metric unavailability is usually a data state (`status: unavailable` with a reason),
not an exception.

## API

- FastAPI under `/api/...`. Every payload carries `schema_version`, and analytical
  payloads also carry metric or model versions.
- Bounded time windows or single frames; explicit units in names and in spec 23.
- `null` for unavailable metrics, never a sentinel such as `-999`.
- Error responses use one stable model: `error {code, message, details}`.
- Query parameters are validated (`Query` bounds), and there is no arbitrary
  file-path access.

## Frontend

- Vanilla ES modules served as static files: no build step, no Node/npm, and
  third-party code vendored with its licence.
- Every named function, class and method has a description comment directly above
  it (`/** ... */`, one line where it fits). Code fits in 120 columns; text inside
  string and template literals (HTML markup) is exempt, because wrapping it would
  change the markup. Without a Node linter these rules are checked by
  `tools/js_style.py`, which `tests/test_code_documentation.py` runs.
- Do not recompute analytics formulas in the browser. The browser presents API
  values and makes display-only transforms (interpolation between rendered frames
  is labelled as display only).
- Keep server data separate from UI state. Pure helpers (`router.js`,
  `pose-buffer.js`, `playback.js`) stay free of DOM access, so tests can run them.
- Reuse Three.js geometry, and window and prefetch timeline requests.
- Visual state exposes quality and missingness. Colours come from design tokens
  (`web/css/tokens.css`), and their contrast is tested.

## Security and privacy

The dataset is public competition data, but still:

- no secrets are committed (`tools/repo_hygiene.py` and `tools/release_check.py`
  scan the tree and history);
- dependencies are pinned;
- there is no arbitrary file-path API access, and query parameters are validated;
- the development server binds to localhost by default;
- there is no telemetry.

## Performance

Profile before optimizing (spec 26). Track:

- ingestion throughput and peak memory;
- feature build time;
- API P50/P95 latency for frame and window endpoints;
- frontend FPS for the reconstruction.

## Documentation-as-code

A code change that alters a metric, a schema, an API response or a UI semantic
updates the corresponding Markdown spec in the same change. The mapping is in
`docs/development/AGENT_WORKFLOW.md`.
