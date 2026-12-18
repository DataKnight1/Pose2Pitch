# Data

## Boundary

Pose2Pitch uses **only** SkillCorner competition data: Open Data for two pose-enabled A-League matches, and the SkillCorner body-pose dataset for the same two matches. It uses no match video, broadcast frames, external tracking, event, scouting or scraped data, and no football fact from outside the files. Internet research may inform libraries and general methods but never adds football observations or labels. Player and team identifiers are preserved exactly as SkillCorner supplies them.

The repository holds code, small synthetic test fixtures, documentation and instructions. It never holds raw or processed match data, pose archives or local databases. `data/raw/` is immutable source data: nothing rewrites, re-encodes or commits it.

Images are display-only. Photos and logos are never downloaded; a user may supply club logos or player photos locally, and the app maps them into a gitignored folder. They are not used in features, models, tests, experiments or outputs.

## Sources

| Match | Fixture | Files |
|---|---|---|
| 1925299 | Brisbane Roar v Perth Glory | match metadata, 10 Hz tracking, Dynamic Events, phases of play, 25 Hz body pose |
| 1996435 | Sydney FC v Adelaide United | the same |

Every file is fetched at the pinned upstream revision `4340d274572876239c154c90bc507a9b3250a656` (`downloads.github_revision` in `config/settings.json`) and checked against hashes published upstream.

| Role | Source | Verified against |
|---|---|---|
| Match metadata, Dynamic Events, phases of play, pose sample | GitHub `SkillCorner/opendata` at the pinned revision | Git blob (when a local clone at the revision is supplied) |
| Tracking (`*_tracking_extrapolated.jsonl`) | The same repository, Git-LFS object | SHA-256 and size of the LFS pointer at the pinned revision |
| Full body pose (`*.jsonl.zip`, 1.3 GB for both) | Hugging Face `SkillCorner/opendata-bodypose`, named by the upstream manifest | SHA-256 and size from `data/bodypose/MANIFEST.json` at the pinned revision |

| File | Size (bytes) | SHA-256 |
|---|---:|---|
| `1925299_tracking_extrapolated.jsonl` | 97,091,519 | `48528be40ad82fa3e2b232e1af8d311705f7d6d119925ef199d2b59ea36fd3c9` |
| `1996435_tracking_extrapolated.jsonl` | 88,634,016 | `f42764d8bde290e8f738fa21141cadbed75408314b0b337bbf1d5a3444540a02` |
| `1925299` pose archive | 623,408,231 | `0415665098d594fb5681815000f7a6312037788a3237910a9f41bb8de5c336a0` |
| `1996435` pose archive | 644,327,811 | `64bcab2be9776172d062521d9a97e0e6f391fc9cacb331f9e42a6fe88cf8434b` |

The downloader never hard-codes a pose URL; it reads the base URL, entry name, size and hash from the manifest. A file that fails verification is quarantined, and the evidence for each accepted file is recorded in the store (`source_files.verified_against`). The official one-phase pose sample is for development only and always yields a store labelled **partial**.

### What the files contain

- **Tracking:** player positions and a ball position at 10 Hz in metres on a 105 x 68 m pitch centred on the origin, with `is_detected` (true when the camera saw the player; false means SkillCorner extrapolated the position). Players are detected in about 58 % (1925299) and 66 % (1996435) of rows, and the ball in about 63 % and 60 % of in-period frames.
- **Body pose:** 25 Hz, 29 named joints per player with `xyz` and a per-joint error estimate `p90_mae_cm`. The pose `z` axis is reliable relative to the player, not as an absolute pitch height. Pose XY differs slightly from tracking XY (median 0.36 m in the official sample).
- **Dynamic Events:** four event types (`player_possession`, `passing_option`, `on_ball_engagement`, `off_ball_run`). Event coordinates are attack-normalised at source; the app turns them back with the row's `attacking_side`. Possession expected value and pressure are populated only on `player_possession` rows.
- **Phases of play:** phases defined while the ball is in play. A phase that ends after its period's last frame is clipped and flagged.

## Store

`process_data.py` builds one DuckDB file, `data/processed/defensive_twin.duckdb`, one transaction per match. `materialize_features.py` adds the derived tables. Full schemas are in `init_schema` of `scripts/pipeline/process_data.py` and `TABLES` in `pose2pitch/data/derived_store.py`.

### Source tables

| Table | One row per | Main columns |
|---|---|---|
| `matches`, `teams`, `players` | match, team, player in a match | SkillCorner ids, names, roles, kit data, pitch size, `home_team_side` per period |
| `tracking_players` | player per 10 Hz frame | `frame`, `period`, `timestamp_ms`, `player_id`, `x`, `y`, `is_detected` |
| `tracking_ball` | 10 Hz frame | ball `x`, `y`, `z`, `is_detected`, `possession_player_id`, `possession_group` |
| `dynamic_events` | Dynamic Events row | `event_id`, `event_type`, `event_subtype`, `period`, `frame`, `frame_end`, `timestamp_ms`, `end_timestamp_ms`, `player_id`, `team_id`, `attacking_side`, `raw_json` with every source column |
| `phases_of_play` | phases row | phase index, period, bounds in frames and ms, phase types, team in possession |
| `pose_source_frames` | non-blank pose record | the original record text, so retention can be audited |
| `pose_skeletons` | pose player entry (null joints kept) | `pose_frame`, `timestamp_ms`, `period`, `player_id`, `joints_json`, `source_observation` |
| `pose_metrics` | pose entry with joints | body axis, knee and hip angles, trunk lean, stance width, `avg_error_cm`, `pose_confidence` (a project-derived 0 to 100 value, `100 x exp(-avg_error_cm / 35)`) |
| `source_files`, `processing_runs` | ingested file, ingest run | name, bytes, `sha256`, `upstream_revision`, `verified_against`, row counts and status |

### Derived tables (schema `derived_v1`)

Every row carries `match_id`, `metric_version` and `pipeline_version`. Keys are unique within `(match_id, metric_version)`, several versions can coexist, and reprocessing a match deletes its derived rows.

| Table | Version | Lineage | Content |
|---|---|---|---|
| `event_window` | `event_windows_v1` | DERIVED | Windows around Dynamic Events that never cross a period: possession start (3 s before, 3 s after), possession end (3 s, 1 s), engagement start (3 s, 3 s) and run start (2 s, 2 s) |
| `player_kinematics_10hz` | `kinematics_v1` | DERIVED | Causal velocity per player and frame: the least-squares slope of positions over the past 0.4 s, null unless all five samples are detected |
| `pose_features_25hz` | `pose_features_v1` (with `facing_v2` and `pose_quality_v1`) | DERIVED; EXPERIMENTAL for facing | Quality flags, usable joint groups, facing status and angle, head-torso delta, trunk twist, knee flexion, stance width and trunk lean |
| `derived_tables` | n/a | n/a | Lineage catalogue: one row per table, match and version with the source revision, input fingerprint, parameters, code commit and dirty flag, row count and time |

The catalogue is also served by `GET /api/provenance` and shown on the models and evidence page.

## Missing data and uncertainty

- **Missing stays missing.** No timestamps are invented, no pose is interpolated across gaps, and nothing is filled for visual smoothness. Rows whose source period and timestamp are null keep both null.
- **Pose entries are all kept.** Null-joint entries stay in `pose_skeletons`, get no `pose_metrics` row, and appear in `pose_features_25hz` with `pose_present = false` and every measurement null.
- **Velocity is null** unless its 400 ms window is complete and detected.
- **Possession value and pressure** stay null outside `player_possession` rows, never zero.
- **Pose uncertainty is data.** The per-joint `p90_mae_cm` is kept and propagated into confidence and filtering. A feature whose joints exceed the gate (15 cm by default) is null, not defaulted. Unknown uncertainty never passes a gate.
- **Pose coverage follows the camera.** Pose exists almost only for camera-detected players: 98.3 % of detected player-frames have pose, but only about 2.7 % (1925299) and 1.5 % (1996435) of extrapolated player-frames do. Any aggregate must say which population it describes.
- **Lower-body features are scarcer** than torso and head: usable in about 65 % of pose observations against about 96 %.

`scripts/pipeline/validate_data.py` checks these invariants on a built store, including catalogue counts, duplicated keys, pose-derived values without pose, and torso facing without a resolved status.

## Facing and its 180-degree ambiguity

A shoulder or hip line gives a lateral body axis. Forward is perpendicular to it, so the axis alone could point either way. The project never claims an unambiguous facing without an explicit resolver and a confidence. `facing_v2` accepts a sign only when independent signals agree:

- **Signals:** shoulder chirality and hip chirality (SkillCorner labels joints left and right; forward is the left-to-right axis rotated by 90 degrees) and a label-free head direction (nose minus the ear midpoint, falling back to nose minus neck). Only XY is used, because pose `z` is relative.
- **Gates:** each signal needs both joints present, `p90_mae_cm` of at most 15 cm on every joint, and a plausible width (shoulders 0.15 to 0.60 m, hips 0.10 to 0.40 m) or head projection (at least 2 cm).
- **Status:** `resolved` needs at least two mutually consistent signals; a pair more than 90 degrees apart is a `conflict`; a single signal is `ambiguous`; none is `unavailable`. Only `resolved` gives a facing angle.
- **Never inputs:** the ball position and the movement direction are not used to choose the sign.
- **Limits:** a whole-body front/back confusion by the pose estimator flips all signals together and cannot be detected from pose. Agreement measures the internal consistency of one estimator. The thresholds are provisional.

When facing is unresolved the torso facing is null, every pose-conditioned metric returns `status: unavailable` with a reason, and none falls back silently to the tracking-only model. The sign-free body axis remains available. On the two matches facing resolves for 97.5 % of pose-present detected frames at the default gates (88.7 % at 10 cm, 99.2 % at 20 cm); results are conditional on that gate.
