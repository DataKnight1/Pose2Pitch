# Data dictionary

The processed store is one DuckDB file, `data/processed/defensive_twin.duckdb` (the
`database` key in
[`config/settings.json`](https://github.com/DataKnight1/Pose2Pitch/blob/main/config/settings.json)).
`scripts/process_data.py` builds the source tables and `scripts/materialize_features.py`
the versioned derived tables. This page lists the tables and the columns an analyst
needs; why the store looks like this is in [Data and lineage](Data-and-Lineage), what
each derived value means in [Metrics reference](Metrics-Reference), and the API that
reads it in [API reference](API-Reference).

Full schemas: `init_schema` in
[`scripts/process_data.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/scripts/process_data.py)
(source tables), `TABLES` in
[`app/derived_store.py`](https://github.com/DataKnight1/Pose2Pitch/blob/main/app/derived_store.py)
(derived tables and catalog), and the contracts in
[spec 06](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md).
Spec 06 opens with the original design; its first table sections describe tables that
were never built. This page follows the code
([issue #16](https://github.com/DataKnight1/Pose2Pitch/issues/16)). In the tables below,
the lineage column uses the four labels of
[Data and lineage](Data-and-Lineage); a dash marks bookkeeping columns, and key columns
copied unchanged into a derived table, which carry no label of their own.

## Keys, clocks and rates

- **Canonical key: `(match_id, period, timestamp_ms)`.** `timestamp_ms` is the
  SkillCorner match clock in integer milliseconds (NORMALIZED). Period 2 restarts at
  45:00 while period 1 runs on into stoppage time, so `timestamp_ms` repeats across
  periods and is never a key on its own
  ([ADR-0004](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0004-period-aware-playback-clock.md)).
- **Rates.** Tracking is 10 Hz (`frame`, 100 ms steps); pose is 25 Hz (`pose_frame`,
  40 ms steps). The documented relationship is `pose_frame = 2.5 × tracking_frame`.
  The two sources are joined through timestamps with explicit rate conversion, never by
  assuming frame ids match; their grids coincide every 200 ms.
- **Events and phases** take `timestamp_ms` from their tracking frame, which is unique
  within a match, not from the period-overlapping `time_start` string.
- **Playback clock.** `clock_ms = timestamp_ms + clock_offset_ms[period]`, with offset 0
  for period 1 and multiples of 200 ms after it. It is DERIVED, computed by the API
  (`app/sync.py`) and never stored over a source column.
- **Coordinates and units.** Pitch positions are in metres with the origin at the pitch
  centre. Pose `z` is reliable relative to the player's centroid, not necessarily as an
  absolute pitch coordinate. Speeds are m/s, times ms, joint uncertainty cm, and angles
  degrees with a `_deg` suffix.

## Source tables

Built by `process_data.py`, one transaction per match.

| Table | One row per | Primary key |
|---|---|---|
| `matches` | match | `match_id` |
| `teams` | team in a match | `(match_id, team_id)` |
| `players` | player in a match | `(match_id, player_id)` |
| `tracking_players` | player per 10 Hz frame | none declared |
| `tracking_ball` | 10 Hz frame | none declared |
| `dynamic_events` | Dynamic Events CSV row | none declared |
| `phases_of_play` | phases-of-play CSV row | none declared |
| `pose_source_frames` | nonblank pose JSONL record | `(match_id, source_member, source_line)` |
| `pose_skeletons` | pose player entry, null joints included | none declared; `(match_id, source_observation)` identifies an entry |
| `pose_metrics` | pose player entry with joints | none declared; `(match_id, source_observation)` |
| `source_files` | ingested source file | `(match_id, role)` |
| `processing_runs` | ingest run | none declared |

### matches

From `{match_id}_match.json`. Key `match_id`.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `match_id` | BIGINT | — | SOURCE | SkillCorner match id |
| `date_time` | VARCHAR | — | SOURCE | Kick-off date and time as supplied |
| `home_team_id`, `away_team_id` | BIGINT | — | SOURCE | Team ids |
| `home_team_name`, `away_team_name` | VARCHAR | — | SOURCE | Team names |
| `home_score`, `away_score` | INTEGER | goals | SOURCE | Final score |
| `pitch_length`, `pitch_width` | DOUBLE | m | SOURCE | Pitch size |
| `home_team_side` | VARCHAR | — | SOURCE | JSON array: the home team's attacking direction in each period |
| `source_kind` | VARCHAR | — | — | `skillcorner` for ingested matches; the API lists only these |
| `raw_json` | VARCHAR | — | SOURCE | The whole match JSON |

### teams

From the match JSON. Key `(match_id, team_id)`.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `team_id` | BIGINT | — | SOURCE | Team id |
| `side` | VARCHAR | — | SOURCE | `home` or `away` |
| `name`, `short_name`, `acronym` | VARCHAR | — | SOURCE | Team names |
| `jersey_color`, `number_color` | VARCHAR | hex | SOURCE | Kit colours |

### players

From the match JSON; no external enrichment. Key `(match_id, player_id)`.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `player_id` | BIGINT | — | SOURCE | SkillCorner player id |
| `team_id` | BIGINT | — | SOURCE | Team id |
| `number` | INTEGER | — | SOURCE | Shirt number |
| `first_name`, `last_name`, `short_name` | VARCHAR | — | SOURCE | Names; `short_name` falls back to first and last name when the source has none |
| `position_name`, `position_group` | VARCHAR | — | SOURCE | Role from `player_role` |
| `trackable_object` | BIGINT | — | SOURCE | Tracking object id |

### tracking_players

Player positions at 10 Hz from `{match_id}_tracking_extrapolated.jsonl`. No declared
key; the analytical key is `(match_id, period, timestamp_ms, player_id)`.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `frame` | BIGINT | 10 Hz frame | SOURCE | Tracking frame, unique within a match |
| `timestamp_ms` | BIGINT | ms | NORMALIZED | Match clock; NULL where the source has none |
| `period` | INTEGER | — | SOURCE | Period; NULL before kick-off and in the half-time gap |
| `player_id` | BIGINT | — | SOURCE | Player id |
| `x`, `y` | DOUBLE | m | SOURCE | Pitch position |
| `is_detected` | BOOLEAN | — | SOURCE | True when the camera saw the player; false means SkillCorner extrapolated the position |

### tracking_ball

Ball and possession at 10 Hz, same file. Same time columns as `tracking_players`;
`frame` is unique within a match.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `x`, `y`, `z` | DOUBLE | m | SOURCE | Ball position |
| `is_detected` | BOOLEAN | — | SOURCE | Ball detected in this frame |
| `possession_player_id` | BIGINT | — | SOURCE | Player in possession |
| `possession_group` | VARCHAR | — | SOURCE | Possession group as supplied |

### dynamic_events

One row per row of `{match_id}_dynamic_events.csv`. No declared key; `event_id`
identifies an event within a match.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `row_number` | BIGINT | — | — | 1-based row order in the CSV |
| `event_id` | VARCHAR | — | SOURCE | Event id |
| `event_type`, `event_subtype` | VARCHAR | — | SOURCE | For example `player_possession`, `on_ball_engagement`, `off_ball_run`, `passing_option` |
| `period` | INTEGER | — | SOURCE | Period |
| `frame`, `frame_end` | BIGINT | 10 Hz frame | SOURCE | Start and end tracking frames |
| `timestamp_ms`, `end_timestamp_ms` | BIGINT | ms | NORMALIZED | Match clock of `frame` and `frame_end`, looked up in tracking |
| `player_id`, `team_id` | BIGINT | — | SOURCE | Acting player and team |
| `attacking_side` | VARCHAR | — | SOURCE | Attacking direction of the row; needed to un-mirror event XY |
| `pressure`, `time_to_impact`, `passing_option_ease` | VARCHAR | — | SOURCE | `overall_pressure_start`, `time_to_impact_start`, `passing_option_ease_start` |
| `epv_total` | DOUBLE | — | SOURCE | `possession_epv_total` (or `pass_epv_total`, `epv_total`) |
| `raw_json` | VARCHAR | — | SOURCE | The whole CSV row, every source column |

Event coordinates are attack-normalized at source and stay in `raw_json`; the API
returns them in tracking coordinates as `x_start_pitch`, `y_start_pitch`.

### phases_of_play

One row per row of `{match_id}_phases_of_play.csv`. No declared key.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `phase_index` | BIGINT | — | SOURCE | Phase `index` |
| `period` | INTEGER | — | SOURCE | Period |
| `start_frame`, `end_frame` | BIGINT | 10 Hz frame | SOURCE | Phase bounds |
| `start_timestamp_ms`, `end_timestamp_ms` | BIGINT | ms | NORMALIZED | Match clock of the bounds, looked up in tracking |
| `in_possession_phase`, `out_of_possession_phase` | VARCHAR | — | SOURCE | `team_in_possession_phase_type`, `team_out_of_possession_phase_type` |
| `team_in_possession_id` | BIGINT | — | SOURCE | Team in possession |
| `attacking_side` | VARCHAR | — | SOURCE | Attacking direction |
| `raw_json` | VARCHAR | — | SOURCE | The whole CSV row |

### pose_source_frames

Every nonblank JSONL record of the pose archive as its original UTF-8 text, empty player
frames included. Key `(match_id, source_member, source_line)`.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `source_member` | VARCHAR | — | SOURCE | Archive member name |
| `source_line` | BIGINT | — | SOURCE | 1-based line number in the member |
| `raw_json` | VARCHAR | — | SOURCE | The exact record text |

### pose_skeletons

One row per source player entry at 25 Hz, including entries with null joints.
`(match_id, source_observation)` identifies an entry.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `pose_frame` | BIGINT | 25 Hz frame | SOURCE | Pose frame |
| `timestamp_ms` | BIGINT | ms | NORMALIZED | Match clock; NULL where the source has none |
| `period` | INTEGER | — | SOURCE | Period |
| `player_id` | BIGINT | — | SOURCE | Player id |
| `joints_json` | VARCHAR | m, cm | SOURCE | All provider joint objects at full precision: the 29 named joints with `xyz` (m) and `p90_mae_cm`, nulls included |
| `source_observation` | BIGINT | — | — | 1-based ordinal of the entry within the match (member name, line, player order); null entries count |

### pose_metrics

Per-entry pose summary computed at ingest; one row per non-empty joint object (empty
entries get no row). It has no `metric_version` column and applies no quality gate: the
versioned, gated features are in `pose_features_25hz`. Joins to `pose_skeletons` on
`(match_id, source_observation)`. It shares that table's time and id columns.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `x`, `y` | DOUBLE | m | SOURCE | Player XY from the pose file, which differs from tracking XY (official sample: median 0.36 m) |
| `body_axis_deg` | DOUBLE | deg | DERIVED | Unsigned body axis in [0, 180) from the hip and shoulder lines; the 180° ambiguity is not resolved |
| `left_knee_deg`, `right_knee_deg` | DOUBLE | deg | DERIVED | 3D hip–knee–ankle angle (180 = straight leg) |
| `left_hip_deg`, `right_hip_deg` | DOUBLE | deg | DERIVED | 3D shoulder–hip–knee angle |
| `trunk_lean_deg` | DOUBLE | deg | DERIVED | Mid-hip-to-neck vector from vertical |
| `stance_width_m` | DOUBLE | m | DERIVED | Horizontal distance between the ankles |
| `avg_error_cm` | DOUBLE | cm | DERIVED | Mean `p90_mae_cm` of shoulders, mid-hip, hips, knees and ankles |
| `pose_confidence` | DOUBLE | 0–100 | DERIVED | `100 × exp(−avg_error_cm / 35)` |

### source_files

Lineage: one row per ingested file. Key `(match_id, role)`.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `role` | VARCHAR | — | — | `match`, `tracking`, `dynamic_events`, `phases_of_play`, and `bodypose` (full archive) or `bodypose_sample` |
| `file_name`, `bytes`, `sha256` | VARCHAR, BIGINT, VARCHAR | bytes | — | The file and its hash |
| `upstream_revision` | VARCHAR | — | — | Pinned upstream revision from the download manifest |
| `verified_against` | VARCHAR | — | — | `lfs_oid`, `upstream_manifest`, `git_blob` or `recorded_only` |
| `recorded_unix` | BIGINT | s | — | When the row was written |

A match's pose status (`full`, `sample`, `unavailable`) follows from its pose role.

### processing_runs

One row per ingest run: `run_id`, `match_id`, `started_unix` and `finished_unix` (s),
`status` (`success` or `failed`), row counts per table (`tracking_rows`, `pose_rows`,
`skeleton_rows`, `event_rows`, `phase_rows`) and `notes`.

## Derived tables (schema `derived_v1`)

Built by `materialize_features.py`
([ADR-0007](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0007-versioned-derived-tables.md)).
Every row carries `match_id`, `metric_version` and `pipeline_version`
(`store_contract_v2`). Keys are unique within `(match_id, metric_version)`, several
versions can coexist, and reprocessing a match deletes its derived rows. The other
lineage fields are stored once per table, match and version in `derived_tables`.

| Table | `metric_version` | Key | Lineage label | Inputs (source roles) |
|---|---|---|---|---|
| `event_window` | `event_windows_v1` | `event_id, selection_rule` | DERIVED | match, tracking, dynamic_events |
| `player_kinematics_10hz` | `kinematics_v1` | `period, player_id, timestamp_ms` | DERIVED | match, tracking |
| `pose_features_25hz` | `pose_features_v1` (with `facing_v2` and `pose_quality_v1`) | `source_observation` | DERIVED; EXPERIMENTAL for facing | match, tracking, bodypose or bodypose_sample |

### event_window (`event_windows_v1`)

Bounded windows around Dynamic Events. Windows never cross a period boundary; an event
without a period or tracking time, or whose anchor lies outside its period, gets none.

| `selection_rule` | Event type | `role_in_event` | Anchor | Before / after |
|---|---|---|---|---|
| `possession_start_m3p3` | `player_possession` | `possessor` | start | 3 s / 3 s |
| `possession_end_m3p1` | `player_possession` | `possessor` | end | 3 s / 1 s |
| `engagement_start_m3p3` | `on_ball_engagement` | `engager` | start | 3 s / 3 s |
| `run_start_m2p2` | `off_ball_run` | `runner` | start | 2 s / 2 s |

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `event_id`, `event_type` | VARCHAR | — | SOURCE | The event |
| `player_id`, `team_id`, `period` | BIGINT, BIGINT, INTEGER | — | SOURCE | Actor and period |
| `role_in_event`, `selection_rule` | VARCHAR | — | DERIVED | The rule that produced the window |
| `anchor_frame` | BIGINT | 10 Hz frame | SOURCE | `frame` or `frame_end` of the event |
| `anchor_timestamp_ms` | BIGINT | ms | NORMALIZED | Match clock of the anchor |
| `anchor_clock_ms` | BIGINT | ms | DERIVED | Playback clock of the anchor |
| `window_start_ms`, `window_end_ms` | BIGINT | ms | DERIVED | Match-clock window, clipped to the period |
| `clipped_to_period` | BOOLEAN | — | DERIVED | True when clipping shortened the window |
| `epv_total`, `pressure` | DOUBLE, VARCHAR | — | SOURCE | Only for `player_possession`; NULL otherwise, never filled |

### player_kinematics_10hz (`kinematics_v1`)

Causal velocity per player and tracking frame. Only rows with a period, a timestamp
and a position are included.

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `period`, `timestamp_ms`, `frame`, `player_id` | INTEGER, BIGINT, BIGINT, BIGINT | — | — | Key (match clock in ms) and tracking frame, from `tracking_players` |
| `x_m`, `y_m` | DOUBLE | m | NORMALIZED | Tracking position |
| `is_detected` | BOOLEAN | — | NORMALIZED | Tracking detection flag |
| `vx_mps`, `vy_mps` | DOUBLE | m/s | DERIVED | Least-squares velocity over `[t − 0.4 s, t]` |
| `speed_mps` | DOUBLE | m/s | DERIVED | Magnitude of the velocity |
| `velocity_window_detected` | BOOLEAN | — | DERIVED | True only when every sample in the window was detected, not extrapolated |

Velocity is NULL unless the window is complete: 5 samples spanning 400 ms.

### pose_features_25hz (`pose_features_v1`)

Facing, quality and posture per pose observation, from `pose_skeletons.joints_json`
only (no tracking, velocity or ball). One row per `pose_skeletons` row, null-joint
entries included. Posture features use only joints that pass the `pose_quality_v1`
gates (per-joint `p90_mae_cm` at most 15 cm). The table has 33 columns; the main ones:

| Column | Type | Unit | Lineage | Meaning |
|---|---|---|---|---|
| `period`, `timestamp_ms`, `pose_frame`, `player_id`, `source_observation` | — | — | — | Copied from `pose_skeletons` |
| `pose_present` | BOOLEAN | — | DERIVED | False for null or empty joints; every derived measurement is then NULL (`facing_status` is `unavailable`, `quality_flags` is `no_pose`) |
| `n_valid_joints`, `n_high_uncertainty` | INTEGER | count | DERIVED | Valid joints, and joints whose `p90_mae_cm` exceeds the gate |
| `median_error_cm` | DOUBLE | cm | DERIVED | Median `p90_mae_cm` of the valid joints |
| `worst_core_error_cm` | DOUBLE | cm | DERIVED | Largest `p90_mae_cm` among shoulders, hips, neck and mid-hip |
| `quality_flags` | VARCHAR | — | DERIVED | Comma-separated: `no_pose`, `invalid_coordinates`, `unknown_uncertainty`, `high_uncertainty`, `bilateral_asymmetry` |
| `usable_torso`, `usable_head`, `usable_lower_body` | BOOLEAN | — | DERIVED | The joints for that purpose pass the gates |
| `facing_status` | VARCHAR | — | EXPERIMENTAL | `resolved`, `ambiguous`, `conflict` or `unavailable` (facing_v2) |
| `torso_facing_deg` | DOUBLE | deg | EXPERIMENTAL | Torso facing in the pitch frame (0 = +x, counter-clockwise); NULL unless resolved |
| `orientation_confidence` | DOUBLE | 0–100 | EXPERIMENTAL | Agreement of the facing signals, not a probability; NULL unless resolved |
| `resolution_method`, `n_agreeing_signals` | VARCHAR, INTEGER | — | EXPERIMENTAL | How facing was resolved and by how many signals |
| `body_axis_deg` | DOUBLE | deg | DERIVED | Unsigned body axis folded to [0, 180) |
| `head_torso_delta_deg` | DOUBLE | deg | EXPERIMENTAL | Signed head direction minus torso facing; resolved facing only |
| `shoulder_hip_delta_deg` | DOUBLE | deg | DERIVED | Signed hip minus shoulder direction (trunk twist) |
| `left_knee_flexion_deg`, `right_knee_flexion_deg` | DOUBLE | deg | DERIVED | 180 minus the hip–knee–ankle angle (0 = straight leg) |
| `stance_width_m` | DOUBLE | m | DERIVED | Horizontal distance between the ankles |
| `trunk_lean_deg` | DOUBLE | deg | DERIVED | Neck minus mid-hip from vertical |

The raw facing signals (`shoulder_chirality_deg`, `hip_chirality_deg`,
`head_direction_deg`, `head_method`) are kept as diagnostics.

### derived_tables (lineage catalog)

One row per `(table_name, match_id, metric_version)`; `/api/provenance` lists it.

| Column | Type | Meaning |
|---|---|---|
| `table_name`, `match_id`, `metric_version` | VARCHAR, BIGINT, VARCHAR | Which table, match and version |
| `schema_version`, `pipeline_version` | VARCHAR | `derived_v1`, `store_contract_v2` |
| `source_revision` | VARCHAR | Upstream revision of the inputs |
| `input_fingerprint` | VARCHAR | SHA-256 over versions, parameters and input file hashes |
| `input_sources_json`, `params_json` | VARCHAR | The inputs and parameters used |
| `code_commit`, `code_dirty` | VARCHAR, BOOLEAN | Code state at materialization |
| `row_count` | BIGINT | Rows written; must equal the table count |
| `generated_at_utc` | VARCHAR | Generation time |

## Null behaviour

- **Missing stays missing.** No fabricated timestamps and no pose interpolated across
  gaps. Rows whose source period and timestamp are null (before kick-off, half-time gap)
  keep `period` and `timestamp_ms` NULL; nothing is computed from `frame × 100` or
  `frame × 40`.
- **Pose entries are all kept.** `pose_skeletons` keeps null-joint entries,
  `pose_metrics` has no row for them, and `pose_features_25hz` keeps them with
  `pose_present = false` and every derived measurement NULL.
- **Facing is NULL unless resolved.** Body facing from shoulders or hips has a 180°
  ambiguity, so `torso_facing_deg` and `orientation_confidence` are NULL unless the
  facing_v2 resolver accepts the signals.
- **Velocity is NULL** unless its 400 ms window is complete.
- **EPV and pressure** are populated by SkillCorner only on `player_possession` rows and
  stay NULL elsewhere, never zero.
- **Phases.** Consecutive phases share their boundary frame at source, so joins use the
  half-open interval `[start_frame, end_frame)`. A phase ending after its period's last
  frame is returned by the API with `crosses_period_boundary = true`.
- **Pose uncertainty is data.** The per-joint `p90_mae_cm` is kept in `joints_json` and
  feeds `avg_error_cm`, `pose_confidence`, `median_error_cm`, `worst_core_error_cm`,
  the quality flags and the 15 cm gates. Values that fail a gate become NULL, not
  defaults.

`scripts/validate_data.py` checks these invariants on a built store, including catalog
counts, duplicated keys, pose-derived values without pose and torso facing without a
resolved status.
