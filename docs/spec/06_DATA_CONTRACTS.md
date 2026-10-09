# Data Contracts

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
