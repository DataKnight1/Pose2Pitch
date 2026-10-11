# Data Contracts

> **Read this first (2026-10-11).** The table sections `match_dim`, `player_dim`,
> `tracking_player_10hz`, `ball_10hz`, `pose_joint_25hz`, `player_frame_25hz`,
> `defensive_features_25hz` and `dynamic_event` are the original design and were never
> built. The design `event_window` section also differs from the implemented table. The
> implemented store is described from "Implemented pose retention v2" onwards, in
> `init_schema` of `scripts/process_data.py` and in `app/derived_store.py`. The rewrite to
> the as-built contract is issue #16.

## Canonical clock

Primary synchronization key:

```text
match_id : int64
period : int8
timestamp_ms : int64
```

Frame IDs are retained as provenance but not used as the only cross-source join key.

## Source frame rates

- XY tracking: **10 Hz**.
- Body pose: **25 Hz**.
- Documented relationship: `pose_frame = 2.5 * tracking_frame`.

Tracking can be interpolated to the 25 Hz canonical clock. Pose is never upsampled merely for visual continuity.

## Table: `match_dim`

| column | type | rule |
|---|---|---|
| match_id | int64 | source ID |
| home_team_id | int64 | source |
| away_team_id | int64 | source |
| home_team_name | str | source |
| away_team_name | str | source |
| home_kit_color | str | source hex |
| away_kit_color | str | source hex |
| pitch_length_m | float | source/derived only if documented |
| pitch_width_m | float | source/derived only if documented |
| schema_version | str | required |

## Table: `player_dim`

| column | type | rule |
|---|---|---|
| match_id | int64 | key |
| player_id | int64 | preserve source ID |
| team_id | int64 | source |
| number | int/nullable | source |
| short_name | str | source |
| role_name | str/nullable | source |
| role_acronym | str/nullable | source |
| start_ms | int64/nullable | lineup interval |
| end_ms | int64/nullable | lineup interval |

Do not add external nationality, portrait URL, market value or biographical enrichment.

## Table: `tracking_player_10hz`

```text
match_id
period
tracking_frame
timestamp_ms
player_id
x_m
y_m
is_detected
possession_group
source_file_hash
```

## Table: `ball_10hz`

```text
match_id
period
tracking_frame
timestamp_ms
x_m
y_m
z_m
is_detected
```

## Table: `pose_joint_25hz`

One row per joint/player/frame.

```text
match_id
period
pose_frame
timestamp_ms
player_id
joint_name
joint_x_m
joint_y_m
joint_z_m
p90_mae_cm
pose_present
```

Allowed `joint_name` values are the 29 names documented by SkillCorner. Reject unknown joints unless source schema version changes.

## Table: `player_frame_25hz`

UI/feature canonical table.

```text
match_id
period
timestamp_ms
player_id
tracking_frame_left
tracking_frame_right
tracking_interpolated : bool
x_m
y_m
vx_mps
vy_mps
speed_mps
accel_mps2
is_detected_tracking
pose_frame
pose_present
pose_quality
orientation_rad
orientation_confidence
...
```

### Tracking interpolation rule

Linear interpolation is allowed between adjacent valid 10 Hz observations for the same player inside a bounded gap. Default maximum gap: **200 ms**. Larger gaps become missing unless an experiment/ADR justifies another policy.

`is_detected` is not interpolated as truth. Preserve source detection states and add a separate derived interpolation flag.

## Pose gap rule

Default: do not synthesize joint coordinates across a missing-pose gap. Optional short-gap smoothing/filling may be tested experimentally but must produce `pose_imputed=true` and must never be the default source for headline metrics.

## Table: `pose_features_25hz`

```text
match_id
period
timestamp_ms
player_id
metric_version
left_knee_angle_deg
right_knee_angle_deg
left_hip_angle_deg
right_hip_angle_deg
trunk_lean_deg
stance_width_m
stance_width_norm
shoulder_axis_rad
hip_axis_rad
body_facing_rad
orientation_confidence
pose_quality
```

## Table: `defensive_features_25hz`

```text
match_id
period
timestamp_ms
player_id
nearest_opponent_id
nearest_opponent_dist_m
ball_dist_m
own_goal_dist_m
angle_to_ball_deg
angle_to_goal_deg
angle_to_relevant_attacker_deg
goal_side_flag
positioning_score
orientation_score
stance_score
movement_score
drs_core
drs_context
metric_version
quality_flag
```

## Table: `dynamic_event`

Retain original identifiers and source columns. Create normalized columns only with explicit mapping. Do not overwrite raw labels.

## Table: `event_window`

```text
match_id
event_id
anchor_timestamp_ms
window_start_ms
window_end_ms
player_id
role_in_event
selection_rule
experiment_id
```

## Unit policy

- position: metres;
- velocity: m/s;
- acceleration: m/s²;
- angles persisted internally in radians where practical, API may expose degrees;
- timestamps: integer milliseconds;
- uncertainty: centimetres as supplied plus normalized quality fields.

## Invariants

- `player_id` belongs to `match_id` player dimension.
- `pose_present=false` implies pose-derived metrics are null unless explicitly marked imputed.
- DRS is null if mandatory components fail quality threshold.
- angle outputs are normalized consistently: signed `[-180°, 180°)` for directional differences; absolute alignment error `[0°, 180°]`.
- every processed table contains schema/pipeline provenance.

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

- `event_window` follows the `event_window` contract above, plus `event_type`,
  `team_id`, `period`, `anchor_frame`, `anchor_clock_ms`, `clipped_to_period`, and
  `epv_total`/`pressure`, which are only non-null for `player_possession` (SOURCE values,
  never filled).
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
