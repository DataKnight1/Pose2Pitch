# Engineering Standards

The standards the codebase follows as built (ADR-0006). The originally planned
mypy/pyright, Pydantic models, Polars and TypeScript strict mode were not adopted.

## Python

- Python 3.11 or newer: NumPy 2.3 requires it, and CI runs 3.13.
- Type annotations on public functions and data models; `dataclasses` for parameter
  sets (`MotionParams`, `PoseParams`, `FacingPolicy`, …).
- `ruff` (pinned in `requirements-dev.txt`, configured in `ruff.toml`) for lint. No
  static type checker is enforced.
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
