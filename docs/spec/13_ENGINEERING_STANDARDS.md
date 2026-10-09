# Engineering Standards

## Python

- Python 3.12 target.
- Type annotations on public functions and data models.
- Ruff for lint/format.
- mypy or pyright for static checking.
- Pydantic for API/config boundaries where useful.
- Prefer vectorized Polars/NumPy for large frame data.
- Stream JSONL input; avoid loading full pose matches into Python objects.

## Functional boundaries

Pure geometry functions should be side-effect free:

```python
angle_between(...)
wrap_angle(...)
joint_angle(...)
resolve_facing_direction(...)
```

I/O and business logic must be separated.

## Configuration

No analytical magic numbers in UI code. Parameters belong in versioned config:

```yaml
metric_version: drs_v0_2
orientation:
  max_error_deg: 90
  min_confidence: 0.70
```

If a number materially affects results, it must be experiment-traceable.

## Logging

Structured logging fields:

```text
run_id
match_id
period
pipeline_stage
schema_version
metric_version
```

Do not log secrets or full raw records unnecessarily.

## Error handling

Differentiate:

- source missing;
- source schema invalid;
- data quality failure;
- processing failure;
- metric unavailable due to quality;
- API validation error.

Metric unavailability is usually data state, not an exception.

## API

- Version prefix if public contract stabilizes, e.g. `/api/v1`.
- Pydantic response models.
- Bounded time windows.
- Explicit units in schema descriptions.
- `null` for unavailable metrics, never sentinel `-999`.
- Error responses include stable code + human message.

## Frontend

- TypeScript strict mode.
- Separate server data from UI state.
- Avoid recomputing analytics formulas in React.
- 3D scene uses memoized geometry and object pooling where appropriate.
- Timeline requests use windowing/pre-fetch.
- Visual state must expose quality/missingness.

## Security/privacy

The dataset is public competition data, but still:

- no secrets committed;
- dependencies pinned/locked;
- avoid arbitrary file-path API access;
- validate query parameters;
- localhost by default for development server;
- no unnecessary telemetry.

## Performance

Profile before optimizing. Track:

- ingestion throughput;
- peak memory;
- feature build time;
- API P50/P95 latency for frame/window endpoints;
- frontend FPS for the synthetic reconstruction.

## Documentation-as-code

A code change that alters a metric/schema/UI semantic must update the corresponding Markdown spec in the same pull request.
