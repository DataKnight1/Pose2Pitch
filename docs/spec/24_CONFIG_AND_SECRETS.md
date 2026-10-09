# Configuration and Secrets Specification

## Principle

Analytical choices are versioned configuration, not hidden constants. Secrets are unnecessary for the public competition data path and must never be required for basic reproduction.

## Configuration hierarchy

```text
configs/base.yaml
configs/matches/{match_id}.yaml            # only if source-specific overrides truly needed
configs/metrics/drs_v0_1.yaml
configs/experiments/{experiment_id}.yaml
```

Precedence:

```text
base < metric config < experiment config < explicit CLI arguments
```

CLI overrides must be captured in the experiment run manifest.

## Example metric config

```yaml
metric_version: drs_v0_1
pose_quality:
  policy_version: pose_quality_v0_1
orientation:
  min_confidence: 0.70
tracking:
  max_interpolation_gap_ms: 200
drs:
  weights:
    positioning: 0.30
    orientation: 0.35
    stance: 0.15
    movement: 0.20
```

Values above are starting experiment parameters, not final validated constants.

## Config validation

Pydantic/config schema must enforce:

- weights non-negative;
- relevant weights sum to 1 within tolerance;
- degrees/radians not mixed;
- gap thresholds non-negative;
- metric version present;
- unknown keys rejected in strict mode.

## Environment variables

Allowed examples:

```text
DEFENSIVE_TWIN_DATA_DIR
DEFENSIVE_TWIN_ARTIFACT_DIR
DEFENSIVE_TWIN_LOG_LEVEL
```

Do not require personal absolute paths in committed config.

## Secrets

The public open-data flow should need no secret. If optional services are later added:

- read from environment;
- document in `.env.example` with empty value;
- never commit `.env`;
- never write secrets into experiment manifests/logs.
