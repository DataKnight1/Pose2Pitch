# Data Pipeline Specification

Stages 0–4 and 10–11 are implemented as described. Where the implementation differs
from the original plan (Parquet staging, a 25 Hz synchronized table, a `uv` CLI), each
stage says so, and the original plan is summarized in
[ADR-0006](adr/0006-as-built-architecture.md). The commands are listed at the end.

## Stage 0 — Acquire

Use official SkillCorner repository and Hugging Face mechanisms at the pinned revision
(`config/settings.json` → `downloads.github_revision`). Verify every file against an
independent reference: the Git-LFS oid for tracking, the upstream `MANIFEST.json` for
pose archives, git blob ids for small files. Store data outside Git.

```text
data/raw/
  <match_id>/
    <match_id>_match.json
    <match_id>_tracking_extrapolated.jsonl
    <match_id>_dynamic_events.csv
    <match_id>_phases_of_play.csv
    <match_id>_bodypose.jsonl.zip        # full pose archive (Hugging Face)
    download_manifest.json               # hashes and verification evidence
  bodypose_sample/                        # official one-phase sample (development only)
```

## Stage 1 — Inventory

Record every file in `data/raw/<MATCH_ID>/download_manifest.json`. Evidence runs
(`--inventory`) also write `artifacts/manifests/data_inventory.json`. Both contain:

- local relative path;
- byte size;
- SHA-256;
- source role;
- match ID;
- acquisition timestamp;
- source revision when known.

No analytics run starts if required files fail manifest validation.

## Stage 2 — Stream ingest

Full pose matches are large. `scripts/process_data.py` streams JSONL frame by frame
and inserts in batches (`processing.batch_rows`) into the DuckDB store
(`data/processed/defensive_twin.duckdb`). It never builds a Python list of a whole
match. Processing runs in transactions with a success record (`processing_runs`), so a
failure never erases an existing match. There is no Parquet staging layer
(ADR-0006).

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

> **As built:** no synchronized 25 Hz table is materialized. Joins go through
> `(period, timestamp_ms)` with explicit tolerances, for example ±20 ms from a 10 Hz
> anchor to the nearest 25 Hz pose observation, plus the playback clock of ADR-0004
> (`app/sync.py`). The rules below still apply to any future materialization.

Planned canonical analysis clock: 25 Hz (ADR-0001, proposed).

For each pose timestamp:

1. find bracketing tracking timestamps;
2. if same player exists and gap is within policy, linearly interpolate XY;
3. carry source frame IDs as left/right provenance;
4. mark `tracking_interpolated=true` unless exact observation;
5. do not convert extrapolated source tracking into “detected”.

Test exact alignment cases implied by the documented 2.5 frame relationship.

## Stage 6 — Derive kinematics

> **As built:** `kinematics_v1` (`app/kinematics.py`). Velocity is the least-squares
> slope over a complete causal 400 ms window (no interpolation), materialized as
> `player_kinematics_10hz` (velocity and speed). Experiments that need acceleration
> compute it causally in their own versioned code.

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

## Stage 12 — UI payloads

The API serves compact, bounded JSON windows straight from the store, with no
separate UI cache. Match Studio episode bundles are cached on disk under
`data/cache/` and keyed by store and code fingerprint. Do not send all 29 joint rows
for every player when the UI requests a single timestamp.

## Pipeline commands

```bash
python scripts/download_data.py [--pose-sample] [--no-pose] [--pose-from MATCH=PATH_OR_URL] [--offline]
python scripts/process_data.py [--matches ...] [--force] [--poses-only] [--pose-source archive|sample|none]
python scripts/materialize_features.py [--match ...] [--tables ...] [--replace] [--force] [--export-parquet]
python scripts/validate_data.py [--allow-partial-pose]
python scripts/audit_sources.py                 # source contracts over the raw files
python scripts/audit_pose_retention.py          # full archive vs store, bounded memory
python scripts/build_reports.py                 # post-match reports
python scripts/bootstrap.py --download --process  # what RUN_DEFENSIVE_TWIN.bat runs
```

All commands are idempotent, or fail clearly when outputs conflict with a different
version.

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
