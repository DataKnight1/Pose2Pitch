# Data Pipeline Specification

## Stage 0 — Acquire

Use official SkillCorner repository/Hugging Face mechanisms. Verify archive checksums where provided. Store data outside Git.

```text
data/raw/skillcorner/
  matches.json
  matches/{match_id}/...
  bodypose/{match_id}.jsonl.zip
```

## Stage 1 — Inventory

Generate `artifacts/manifests/data_inventory.json` containing:

- local relative path;
- byte size;
- SHA-256;
- source role;
- match ID;
- acquisition timestamp;
- source revision when known.

No analytics run starts if required files fail manifest validation.

## Stage 2 — Stream ingest

Full pose matches are large. Process JSONL frame-by-frame and write partitioned Parquet rather than constructing a Python list of the entire match.

Recommended partitions:

```text
match_id=<id>/period=<p>/chunk=<nnn>/part.parquet
```

Target row group sizes should be tuned empirically; avoid thousands of tiny files.

## Stage 3 — Validate source schemas

Validation examples:

- expected match ID;
- periods valid;
- timestamps monotonic within period where expected;
- player IDs known;
- joint names in canonical set;
- `p90_mae_cm >= 0` when present;
- frame-rate sanity;
- pitch coordinate plausibility;
- duplicated `(frame, player, joint)` rows rejected/quarantined.

Generate a data-quality report for every match.

## Stage 4 — Normalize timestamps

Parse source timestamp to `timestamp_ms` relative to match clock/period according to source semantics. Retain original timestamp string/frames for audit.

Do not infer synchronization from UI playback timing.

## Stage 5 — Synchronize tracking to pose clock

Canonical analysis clock: 25 Hz.

For each pose timestamp:

1. find bracketing tracking timestamps;
2. if same player exists and gap is within policy, linearly interpolate XY;
3. carry source frame IDs as left/right provenance;
4. mark `tracking_interpolated=true` unless exact observation;
5. do not convert extrapolated source tracking into “detected”.

Test exact alignment cases implied by the documented 2.5 frame relationship.

## Stage 6 — Derive kinematics

Position should be smoothed before high-order derivatives. Smoothing policy is experiment-controlled and versioned.

Suggested candidates:

- Savitzky–Golay over short windows;
- low-pass filter;
- robust local polynomial.

Do not pick parameters solely because a plot looks smooth. Evaluate against noise/stability and preserve edge handling.

Compute:

```text
vx, vy
speed
ax, ay
acceleration magnitude
movement direction
```

## Stage 7 — Pose quality

At frame/player level calculate:

- required joints present;
- median/maximum uncertainty across required joints;
- shoulder-pair quality;
- hip-pair quality;
- lower-limb quality;
- orientation confidence.

Quality thresholds live in configuration and are tracked by experiment.

## Stage 8 — Pose geometry

Compute only from accepted joints. See `08_POSE_ANALYTICS.md`.

## Stage 9 — Defensive context

For each defender/time:

- own goal point/direction;
- ball distance/direction;
- opponent distances;
- relevant attacker selection;
- goal-side status;
- defensive-line context;
- event/phase context where temporally applicable.

## Stage 10 — Materialize metrics

Create versioned feature tables and DRS components. Never overwrite previous metric-version artifacts during experiments.

## Stage 11 — Event windows

Materialize windows around pre-defined event families. Suggested default `[-3 s, +3 s]`; longer context may use `[-10 s,+5 s]`.

Store selection criteria, not only timestamps.

### As built (2026-10-10, ADR-0007)

Stages 10–11 are implemented by `scripts/materialize_features.py`
(`app/derived_store.py`, schema `derived_v1`). It writes `event_window`,
`player_kinematics_10hz` and `pose_features_25hz` into the processed store with a
lineage catalog (`derived_tables`). It is idempotent (`up_to_date`). Changed inputs
fail with a clear message unless `--replace` is given. `--force` refreshes code lineage,
and `--export-parquet` writes spec 12 datasets. DRS components (`defensive_features_25hz`)
are not materialized yet. They are computed per request (`app/services.py`).

## Stage 12 — UI cache

Generate compact player-frame payloads or Arrow/Parquet slices optimized for the API. Do not send all 29 joint rows for every player when the UI requests a single timestamp.

## Pipeline CLI

Target commands:

```bash
uv run defensive-twin data verify
uv run defensive-twin ingest --match 1925299
uv run defensive-twin features --match 1925299
uv run defensive-twin events --match 1925299
uv run defensive-twin build-ui --match 1925299
uv run defensive-twin validate --match 1925299
```

All commands should be idempotent or fail clearly when outputs conflict with a different version.

## Implemented full-pose retention

The Python importer now retains every source player entry and complete joint
payload at 25 Hz, plus exact nonblank JSONL frame text. There is no skeleton
stride setting. Null observations are retained, while derived pose metrics
remain restricted to nonempty joint objects. See `30_TEAM_POSE_PLAYBACK.md`.

To rebuild an existing processed store, first copy it to a separate staging
database, then use the supported Python commands (no Node/npm required):

```powershell
python scripts/process_data.py --poses-only --database data/processed/staging.duckdb
python scripts/validate_data.py --database data/processed/staging.duckdb
python scripts/audit_pose_retention.py --database data/processed/staging.duckdb
```

Both validation commands must pass before changing `config/settings.json` to
the rebuilt database and restarting the local server. Keep the former store as
a rollback copy. The audit verifies original frame text and full joint records,
including their source observation identities and uncertainty. Processing
transactions include success records; failures do not erase existing matches.

The 15-second browser windows and bounded cache control transfer/memory only.
They do not downsample or delete data. The timeline returns all observations
within its requested interval.
