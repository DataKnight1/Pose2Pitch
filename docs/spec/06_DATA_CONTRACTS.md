# Data Contracts

This is the implemented DuckDB contract. Source DDL lives in
[`scripts/process_data.py`](../../scripts/process_data.py) and derived DDL in
[`app/derived_store.py`](../../app/derived_store.py). See the
[data dictionary](../../wiki/Data-Dictionary.md) for columns and types, and the
[archived design](../archive/06_ORIGINAL_DATA_DESIGN.md) for tables that were proposed
but never shipped.

## Source tables

| Tables | Contract |
|---|---|
| `matches`, `teams`, `players` | Fixture, team and roster metadata |
| `tracking_players`, `tracking_ball` | 10 Hz tracking, with pitch coordinates `x` and `y` in metres |
| `dynamic_events`, `phases_of_play` | Provider event and phase rows, with normalized clock fields |
| `pose_source_frames`, `pose_skeletons` | 25 Hz pose source records, including missing observations |
| `pose_metrics` | Frozen legacy read model; see below |
| `source_files`, `processing_runs` | Input verification and processing records |

## Legacy pose metrics

`pose_metrics` is a frozen legacy definition in the store contract. It has no
per-row `metric_version`. Its body axis, knee and hip angles, trunk lean, stance width
and pose confidence are kept for existing consumers, including the timeline and
DRS stance component. Do not silently change these computations. New definitions
belong in a versioned derived table, with explicit consumer migration and tests.
This decision is documentation-only; it does not change existing databases or results.

## Implemented pose retention v2

- `pose_source_frames`: `match_id, source_member, source_line, raw_json`;
  exact nonblank source-frame text, including empty observations.
- `pose_skeletons`: existing identifiers and `joints_json`, plus
  `source_observation`. Full provider joint objects and precision are retained,
  including null joints and per-joint `p90_mae_cm`.
- `pose_metrics`: existing deterministic derived fields plus the same
  `source_observation` ordinal. Empty joint objects create no metric row.
- `(match_id, source_observation)` identifies an original player-array entry.
  It is independent of nullable or repeated frame/timestamp/player fields.

Full retention rules, legacy migration and the source reconciliation gate are
specified in `30_TEAM_POSE_PLAYBACK.md`.

## Implemented store contract v2 (2026-10-10)

Source facts and defect IDs are in `docs/data/SKILLCORNER_DATA_AUDIT.md`.

### Time keys (ADR-0004)

- `timestamp_ms` (NORMALIZED) is the SkillCorner match clock and repeats across
  periods. Every query and join uses `(match_id, period, timestamp_ms)`.
- Rows whose source `period`/`timestamp` are null (pre-kick-off and half-time gap)
  keep `period = NULL` and `timestamp_ms = NULL`; no `frame*100` or `frame*40` value
  is fabricated (tracking, pose, events, phases).
- `clock_ms` (DERIVED, API only, never stored over source columns):
  `timestamp_ms + periods[].clock_offset_ms`; see `app/sync.py`.
- Events and phases derive `timestamp_ms` from their tracking `frame` (globally
  unique), not from the period-overlapping `time_start` string.

### Columns added

| table | column | lineage | rule |
|---|---|---|---|
| `matches` | `home_team_side` | SOURCE | JSON array, one attacking direction per period |
| `dynamic_events` | `event_id`, `period`, `frame_end`, `event_subtype`, `attacking_side` | SOURCE | copied by name |
| `dynamic_events` | `end_timestamp_ms` | NORMALIZED | from `frame_end` via tracking |
| `phases_of_play` | `period`, `phase_index`, `team_in_possession_id`, `attacking_side` | SOURCE | copied by name |
| `source_files` | `match_id, role, file_name, bytes, sha256, upstream_revision, verified_against, recorded_unix` | lineage | one row per ingested file |

`verified_against` ∈ `lfs_oid` (tracking), `upstream_manifest` (pose archive),
`git_blob` (small files checked against a clone at the pinned revision),
`recorded_only` (hash recorded without an independent reference).

### Null semantics

- EPV and pressure/difficulty fields are populated by SkillCorner only on
  `player_possession` rows; they stay null elsewhere (validated).
- Event `x_*/y_*` are attack-normalized at source. Consumers convert with
  `app.pitch_geometry.event_xy_to_tracking(x, y, attacking_side)`; the API exposes
  `x_start_pitch/y_start_pitch`.
- Phase intervals are inclusive at source and consecutive phases share their boundary
  frame (732 such pairs across both matches, none overlapping further). Every join
  uses the half-open interval `[start_frame, end_frame)` so a frame belongs to exactly
  one phase (otherwise rows are silently duplicated).
- A phase whose `end_frame` lies beyond its period's last frame (1925299 phase 251,
  1996435 phase 241) is returned with `crosses_period_boundary = true`.

### Pose sources

`process_data.py --pose-source archive|sample|none`. Only `archive` (the verified
Hugging Face file) supports headline results. `sample` ingests the official one-phase
sample for development and real-data checks; `none` leaves pose unavailable. The
status is recorded in `source_files` and exposed as `meta.pose_source.status`
(`full`, `sample`, `unavailable`). `validate_data.py` fails on non-full pose unless
`--allow-partial-pose` is given, and then reports the store as PARTIAL.

### Pose XY vs tracking XY

The pose file carries its own player XY, which differs from the tracking file's XY
(sample median 0.36 m at exactly aligned frames) and agrees with the skeleton
(midHip median 0.09 m). Joint-relative geometry uses the pose file's coordinates.


## Implemented derived tables (derived_v1, ADR-0007)

Materialized by `scripts/materialize_features.py`. Every row carries `match_id`,
`metric_version` and `pipeline_version` (`store_contract_v2`). The other spec 02 lineage
fields are stored once per (table, match, version) in `derived_tables`. Several metric
versions can coexist. Unique keys are within `(match_id, metric_version)`.

| Table | Version | Key | Lineage label | Inputs (fingerprinted roles) |
|---|---|---|---|---|
| `event_window` | `event_windows_v1` | `event_id, selection_rule` | DERIVED | match, tracking, dynamic_events |
| `player_kinematics_10hz` | `kinematics_v1` | `period, player_id, timestamp_ms` | DERIVED | match, tracking |
| `pose_features_25hz` | `pose_features_v1` (+ `facing_v2`, `pose_quality_v1` in params) | `source_observation` | DERIVED / EXPERIMENTAL (facing) | match, tracking, bodypose / bodypose_sample |

- `event_window` stores the selected event anchor, period, window and clipping state.
  `epv_total` and `pressure` are only non-null for `player_possession` (SOURCE values,
  never filled). See the [data dictionary](../../wiki/Data-Dictionary.md) for all columns.
- `player_kinematics_10hz` carries source position and detection flag (NORMALIZED), plus
  causal least-squares velocity over `[t − 0.4 s, t]` (`vx_mps`, `vy_mps`, `speed_mps`).
  Velocity is NULL unless the window is complete (5 samples, 400 ms span).
  `velocity_window_detected` is true only when every window sample was detected rather
  than extrapolated.
- `pose_features_25hz` has one row per source pose observation, null-joint entries
  included (`pose_present = false`, every derived value NULL). It holds quality summary
  (`n_valid_joints`, `n_high_uncertainty`, `median_error_cm`, `worst_core_error_cm`,
  `quality_flags`, `usable_*`), and facing_v2 outputs: `facing_status`; `torso_facing_deg`,
  `orientation_confidence` and `resolution_method` only when resolved; the folded
  `body_axis_deg`; raw signal diagnostics `shoulder_/hip_chirality_deg`,
  `head_direction_deg`, `head_method`. It also holds `head_torso_delta_deg` (resolved
  only), `shoulder_hip_delta_deg`, knee flexion, stance width and trunk lean. Angles are
  degrees, as named. No tracking, velocity or ball input is used. The hip-vs-player
  placement check of `pose_quality_v1` is therefore not applied in this table.
- Invariants checked by `validate_data.py`: the catalog row count equals the table count;
  no duplicated keys; no (match, version) group without a catalog entry; no pose-derived
  value without pose; no torso facing unless resolved.
- `delete_match` / `rebuild_pose` in `process_data.py` drop the affected derived rows and
  catalog entries.
