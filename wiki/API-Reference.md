# API reference

FastAPI serves the web app from the processed DuckDB store. Core and match data
routes live in `app/server.py`, analytics and evidence in `app/analytics_api.py`
and Defensive Twin in `app/twin_api.py`. See [Architecture](Architecture),
[Data dictionary](Data-Dictionary) and [Metrics reference](Metrics-Reference).
The normative contract is
[spec 23](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/23_API_CONTRACT.md).
This page lists the routes the code serves. The original `/api/v1` design is archived and was never built.

## Start the server

```bash
python -m app.server                      # http://127.0.0.1:8000
python -m app.server --port 8001 --open   # another port, and open a browser
```

`--host` and `--port` default to `server.host` (`127.0.0.1`) and `server.port` (`8000`) in
[`config/settings.json`](https://github.com/DataKnight1/Pose2Pitch/blob/main/config/settings.json).
On start-up the server precomputes the curated Match Studio episodes in the background;
a failure there is only logged. If the [processed store](Getting-Started) is absent,
match routes answer 503. Health, Insights, provenance and Defensive Twin research
can still report availability or recorded results.

FastAPI's interactive documentation is left on: Swagger UI at
http://127.0.0.1:8000/docs, ReDoc at `/redoc` and the OpenAPI schema at `/openapi.json`.
The JSON routes declare no response models (`response_model=None`), so these pages list
paths and parameters but not response bodies; spec 23 and the topic specs describe those.

## Conventions

Every route is `GET`. `{match_id}` and `{player_id}` are SkillCorner integer ids;
`{episode_id}` is a Dynamic Events `event_id`. The time parameters are shared:

| Parameter | Values | Meaning |
|---|---|---|
| `timestamp_ms`, `start_ms`, `center_ms` | integer ≥ 0 | Match-clock milliseconds, or playback-clock milliseconds with `timebase=playback` |
| `period` | 1–5, optional | The period. Without it the server picks the only period containing the time, else the earliest one, else the nearest one |
| `timebase` | `match` (default), `playback` | Which clock the time parameter is on ([ADR-0004](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0004-period-aware-playback-clock.md)) |

Point-in-time responses report `period` and `period_resolution` (`explicit`, `unique`,
`playback_clock`, `ambiguous_earliest` or `nearest_period`). Frames, points and events
carry the derived playback clock `clock_ms`. Missing data is `null` or an explicit
`status: "unavailable"` with a `reason`, returned with HTTP 200.

## Core match data

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/health` | — | `status`, `database_exists`, `database` (store path relative to the repository), `project` |
| GET | `/api/matches` | — | Array of the configured SkillCorner matches in the store: ids, team ids and names, score, pitch size, `source_kind` |
| GET | `/api/matches/{match_id}/meta` | — | Match row, `teams`, `players`, `periods[]` (bounds, frames, clock offsets, attacking side per team), timestamp and clock bounds, first pose time, `pose_source`, `clock` definition |
| GET | `/api/matches/{match_id}/context` | `timestamp_ms` (required), `period`, `timebase` | The 8 nearest Dynamic Events of that period (with `x_start_pitch`, `y_start_pitch`, `clock_ms`) and the phase of play containing the nearest tracking frame (`crosses_period_boundary`) |

## Playback and pose

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/matches/{match_id}/segment` | `start_ms` (default 0), `duration_ms` (1000–120000, default 30000), `include_pose` (default `false`), `timebase`, `period` | Tracking frames keyed by `(period, timestamp_ms)` with `clock_ms`, players (`x`, `y`, `is_detected`, `speed_mps`) and ball, plus the per-period `windows`; with `include_pose=true` also `pose_schema_version: "1"` and measured `pose_samples` (240 ms guard each side) |
| GET | `/api/matches/{match_id}/players/{player_id}/snapshot` | `timestamp_ms` (required), `period`, `timebase` | One player at the nearest tracking frame: tracking, ball, pose and skeleton with their age, `facing` (facing_v2), `context` (distances, bearings, goal side), `drs` (drs_v0_3, EXPERIMENTAL), `metric_versions` |
| GET | `/api/matches/{match_id}/players/{player_id}/timeline` | `center_ms` (required), `window_ms` (5000–120000, default 30000), `period`, `timebase` | Every pose observation of the player in `[center_ms − window_ms, center_ms]`, one period only: `stance_score` (EXPERIMENTAL), knee angles, `pose_confidence`; `sampling: "all_observations"`, `source_rate_hz: 25` |

Clients can advertise `Accept-Encoding: gzip` to compress large segments. Browsers
decode these responses automatically. Timing, IDs and joint values are unchanged.

## Defensive Twin

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/matches/{match_id}/defensive-twin` | `period` and `timestamp_ms` required. Optional `player_id`, `target_player_id`, `cell_m` and `horizon_ms` | Bounded tracking, pose, readiness, field maps and tactical context. Observed outcomes stay separate. |
| GET | `/api/matches/{match_id}/defensive-twin/episodes` | `event_type` or `anatomy=true` | Recorded episodes and period-aware clocks. Anatomy filters for available pose and readiness. |
| GET | `/api/defensive-twin/research` | — | Held-out engagement and spatial results, or the reason a record is unavailable. |

## Analytics (EXPERIMENTAL)

One frame per request. The four frame endpoints take `timestamp_ms` (required), `period`
and `timebase`, and return `schema_version`, `match_id`, `period`, `period_resolution`,
`timestamp_ms`, `clock_ms`, `frame`, `lineage: "EXPERIMENTAL"`, `limitations` and their
model versions. A known player who is not on the pitch at that frame gives
`status: "unavailable"`, `reason: "player_not_tracked_at_frame"` (HTTP 200).
Definitions: [spec 31](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md).

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/matches/{match_id}/players/{player_id}/reachability` | common, `horizon_ms` (200–3000, default 1000) | `xy` reachable disk (reach_xy_v1), `facing`, `pose` boundary of 36 points (reach_pose_v1, `calibrated: false`, only with resolved facing), `calibrated_horizon` |
| GET | `/api/matches/{match_id}/space` | common, `cell_m` (2–10, default 3) | Accessible and valued space of both teams on a grid (interception_v1); `grid.owner` is 1 attack first, 0 contested, −1 defence first |
| GET | `/api/matches/{match_id}/players/{player_id}/vision` | common, `cell_m` (2–10, default 3) | Head estimate, per-player `targets[]` with `p_visible`, and `grid.p_visible` (visual_access_v1): geometric access, not gaze |
| GET | `/api/matches/{match_id}/players/{player_id}/options` | common | Passing options (opportunities_v1) with `p_visible`, and `awareness` metrics |
| GET | `/api/matches/{match_id}/performance-review` | — | Whole-match physical-demand review (`demo_physical_risk_v0_1`, labelled EXPERIMENTAL, non-medical): per-player and per-team load, thresholds, flags, limitations ([spec 28](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/28_DEMO_PERFORMANCE_RISK_MODEL.md)) |
| GET | `/api/threat-surface` | — | Expected threat per pitch square for a left-to-right attack (`threat_surface_v1`) |
| GET | `/api/matches/{match_id}/pitch-control` | `start_clock_ms`, `duration_ms`, `step_ms` | Which team reaches each square first, per sample (`pitch_control_v1`, EXPERIMENTAL) |
| GET | `/api/matches/{match_id}/body-load` | — | Potential-risk actions and the limb that carries them (`body_load_v1`, EXPERIMENTAL, not an injury prediction) |
| GET | `/api/matches/{match_id}/live` | — | Dated events and running totals for the live data drawer (`live_match_v1`) |

Unavailable reasons: reachability `incomplete_velocity_window`, `pose_missing`,
`facing_unresolved`; space `no_team_in_possession`, `ball_untracked`,
`attack_direction_unknown`, `insufficient_player_states`; vision `pose_missing`,
`head_unavailable`; options `attack_direction_unknown`.

## Episodes and insights (EXPERIMENTAL)

Definitions and narrative policy:
[spec 32](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md).

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/matches/{match_id}/episodes` | — | `episode_list_v1`: engagement episodes with pose status and outcome, `rule`, `funnel`; `status: "unavailable"` while the derived tables are not materialized |
| GET | `/api/matches/{match_id}/episodes/{episode_id}` | — | `episode_v1` bundle for Match Studio: window, actors, frames, focal-player series, options, events, quality, model versions, narrative, limitations |
| GET | `/api/matches/{match_id}/episodes/{episode_id}/pose` | `player_id` (required) | Measured skeletons of one player inside the episode window (`lineage: "SOURCE"`, never interpolated) |
| GET | `/api/insights` | — | `insights_v1` cards in `insight_rule_v2` order; without a store, only experiment-record cards |

## Reports and provenance

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/matches/{match_id}/report` | — | Post-match report (`post_match_report_v1`) under the claim policy of [spec 27](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/27_ANALYTICAL_REPORTING.md) |
| GET | `/api/provenance` | — | Metric and model `versions`, `upstream_revision`, `inventory_available`, `pose_status` per match, the `derived_tables` catalog, experiment records (`status`, `git_commit`, `not_evidence`, `superseded`) |

## Match data and static files

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/api/matches/{match_id}/events` | `period`, `event_type`, `player_id`, `clock_ms`, `offset`, `limit` | Paginated Dynamic Events records from the processed store ([spec 29](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/29_MATCH_DATA_PAGES.md)) |
| GET | `/` | — | The web app (`web/index.html`) |
| GET | `/css/…`, `/js/…`, `/assets/…` | — | Static files from `web/` |

## Errors

The error model, with `detail` kept for existing clients:

```json
{
  "detail": "Unknown player 999 for match 1925299",
  "error": {
    "code": "PLAYER_NOT_FOUND",
    "message": "Unknown player 999 for match 1925299",
    "details": {}
  }
}
```

The exception handlers in `app/server.py` define these codes:

| HTTP | Code | When |
|---|---|---|
| 404 | `MATCH_NOT_PROCESSED` | The match id is not configured, or is configured but not in the store |
| 404 | `PLAYER_NOT_FOUND` | The player id is not in the match |
| 404 | `EPISODE_NOT_FOUND` | The episode id is not an episode of the match |
| 422 | `INVALID_TIME_WINDOW` | Invalid time, period or window, or service-level validation failure |
| 422 | `INVALID_PARAMETER` | Another path or query argument failed type or range validation |
| 503 | `MATCH_NOT_PROCESSED` | The processed store file does not exist |

Type and range errors now have a readable `detail` string. The invalid field
names appear in `error.details.fields` without echoing rejected inputs.

## Rules

- **Read-only.** There are only `GET` routes, and the store is opened read-only
  (`app/db.py`). The API never writes to the store or to `data/raw/`; its only write is
  a disposable episode cache under the gitignored `data/cache/`.
- **Configured matches only.** Every match route first checks the id against `matches`
  in `config/settings.json` (1925299 and 1996435); any other id is a 404.
  `/api/matches` returns only `source_kind = skillcorner` rows for those ids.
- **No raw files.** Tracking and Events read processed rows. There is no
  raw-file download, directory listing or upload endpoint.
- **Bounded requests.** A segment is at most 120 s, a timeline 5–120 s, and each
  analytical request covers one frame.
- **Null means unavailable.** Nothing is filled with a default: missing values are
  `null` or an explicit unavailable state with a reason.
- **Lineage and provenance travel with the data.** Responses carry `schema_version`,
  metric or model versions (`metric_versions`, `model_versions`, `metric_version`,
  `episode_version` and similar), a `lineage` label where the spec requires one
  (`EXPERIMENTAL` on analytical endpoints), `limitations` on
  experimental payloads, and `pose_source` (`full`, `sample` or `unavailable`, with file
  hash and verification). `/api/provenance` lists the derived-table catalog.
- **Contract changes.** A change to a response schema updates spec 23 (and the topic
  spec) and adds or modifies tests in the same change
  ([AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md) §4.4).
  Record an ADR when it affects architecture, synchronization or metric semantics.
