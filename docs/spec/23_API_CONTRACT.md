# API Contract Specification

> **Read this first (2026-10-11).** The sections from `GET /api/v1/matches` to
> `GET /api/v1/matches/{match_id}/players/{player_id}/metrics` are the original design:
> those `/api/v1` routes were never built. Of the stable error codes below, the code sends
> `MATCH_NOT_PROCESSED`, `PLAYER_NOT_FOUND`, `EPISODE_NOT_FOUND` and
> `INVALID_TIME_WINDOW`. The implemented API is the `/api/...` routes described from
> "Implemented contract changes" onwards, in `app/server.py`, `app/analytics_api.py` and
> `app/readers.py`. The rewrite to the as-built contract is issue #16.

## Principles

- Read-only analytics API for the competition dashboard.
- No general raw-file download endpoint. The local SkillCorner readers have a
  four-file, configured-match allowlist; see [reader contract](29_SKILLCORNER_READERS.md).
- Every response includes schema/version metadata.
- Time-window APIs are bounded.
- Null means unavailable; never fabricate defaults.

Implemented team-body playback extends `/api/matches/{match_id}/segment` with
opt-in `include_pose=true`, and adds skeleton timing metadata to snapshots.
See [Team Pose Playback v1](30_TEAM_POSE_PLAYBACK.md) for fields and join tolerances.

## Common envelope

```json
{
  "schema_version": "1.0",
  "pipeline_version": "0.1.0",
  "match_id": 1925299,
  "data": {}
}
```

Metric payloads additionally include:

```json
{
  "metric_version": "drs_v0_2"
}
```

## `GET /api/v1/matches`

Return only processed/supported matches plus build status.

The currently implemented `GET /api/matches` returns an array restricted to
`source_kind = skillcorner` and match IDs in `config/settings.json`. Synthetic
fixtures are excluded. Existing synthetic rows are removed transactionally by
the processing maintenance step; this does not change the response fields.

```json
{
  "matches": [
    {
      "match_id": 1925299,
      "home_team": "Brisbane FC",
      "away_team": "Perth Glory",
      "pose_available": true
    }
  ]
}
```

## `GET /api/v1/matches/{match_id}`

Metadata, periods, pitch metadata, team colours, score and processing versions.

## `GET /api/v1/matches/{match_id}/players`

Return player dimension only. Do not include external enrichments.

## `GET /api/v1/matches/{match_id}/frame`

Query:

```text
timestamp_ms=<int>
```

Response includes:

- nearest canonical frame timestamp;
- players' compact XY/state;
- ball;
- selected event/phase context;
- optional pose for requested/selected player only unless `include_pose=all` is explicitly supported.

## `GET /api/v1/matches/{match_id}/window`

Query:

```text
start_ms
end_ms
player_id optional
fields optional whitelist
```

Server enforces maximum duration. Return decimated points only if caller explicitly requests a visual sampling level; analytical exports must use full-resolution materialized data.

## `GET /api/v1/matches/{match_id}/events`

Filters:

```text
period
event_family
player_id
start_ms
end_ms
```

## `GET /api/v1/matches/{match_id}/events/{event_id}/window`

Returns precomputed event window and key defender candidates.

## `GET /api/v1/matches/{match_id}/players/{player_id}/metrics`

Returns time series:

```text
timestamp_ms
drs_core
drs_context
orientation_score
positioning_score
stance_score
movement_score
quality_flag
```

## `GET /api/matches/{match_id}/performance-review`

Local dashboard endpoint for whole-match physical demand and pose-quality
review. The endpoint is read-only and derived from the processed DuckDB store.

Response:

```json
{
  "schema_version": "1.0",
  "match_id": 1925299,
  "metric_version": "demo_physical_risk_v0_1",
  "label": "EXPERIMENTAL",
  "limitations": [
    "Demo monitoring score only; not medical injury prediction."
  ],
  "thresholds": {
    "high_intensity_mps": 5.5,
    "sprint_mps": 7.0,
    "high_accel_mps2": 3.0,
    "high_decel_mps2": -3.0
  },
  "team_summaries": [],
  "players": [
    {
      "player_id": 966115,
      "team_id": 1802,
      "distance_m": 3336.5,
      "high_intensity_distance_m": 269.1,
      "sprint_count": 9,
      "pose_coverage_pct": 82.3,
      "demo_risk_score": 74.2,
      "flags": [
        {
          "code": "SPRINT_SPIKE_DEMO",
          "severity": "watch",
          "message": "Sprint activity sits near the top of this match cohort."
        }
      ]
    }
  ]
}
```

This endpoint intentionally uses the non-`/api/v1` dashboard namespace used by
the current application. A future public API stabilization can mirror it under
`/api/v1`.

## Error model

```json
{
  "error": {
    "code": "POSE_UNAVAILABLE",
    "message": "Pose is unavailable for the selected player and timestamp.",
    "details": {}
  }
}
```

Stable codes:

- `MATCH_NOT_PROCESSED`
- `PLAYER_NOT_FOUND`
- `INVALID_TIME_WINDOW`
- `POSE_UNAVAILABLE`
- `LOW_POSE_QUALITY`
- `SCHEMA_MISMATCH`
- `INTERNAL_PROCESSING_ERROR`
- `EPISODE_NOT_FOUND` (ux_v2)

## Caching

- immutable processed match versions can use ETags/hash keys;
- API cache key includes match ID + pipeline/metric version + query;
- never cache one metric version under another version key.

## Implemented contract changes (schema_version 1.1, 2026-10-10)

Additive; existing fields keep their meaning except where noted.

- `segment`, `snapshot`, `timeline`, `context` accept `period` (1–5) and
  `timebase=match|playback` (default `match`). With `timebase=playback`, `start_ms`,
  `timestamp_ms` and `center_ms` are playback-clock values (ADR-0004).
- Segment frames are keyed by `(period, timestamp_ms)` and never merged across
  periods; each frame and pose sample carries `clock_ms`. The response lists the
  per-period `windows` it covered.
- `meta` adds `periods[]` (bounds, frames, clock offsets, attacking side per team),
  `min_clock_ms`, `max_clock_ms`, `first_pose_period`, `first_pose_clock_ms`,
  `pose_source {status, file, sha256, verified_against, detail}` and drops the raw
  match JSON blob.
- `snapshot` adds `period_resolution`, `clock_ms`, `metric_versions`,
  `context.attacking_side`, `context.own_goal_xy`, `context.axis_to_ball_deg`,
  `context.velocity_mps`; `facing` follows facing_v2 (null `facing_deg` unless
  resolved); `drs` follows drs_v0_3.
- `context` events add `event_id`, `event_subtype`, `frame_end`, `period`,
  `attacking_side`, `clock_ms`, `x_start_pitch`, `y_start_pitch`; phases add
  `crosses_period_boundary`.
- Errors use the documented model, plus `detail` for existing clients:
  `{"detail": msg, "error": {"code", "message", "details"}}` — 404
  `MATCH_NOT_PROCESSED`/`PLAYER_NOT_FOUND` (unconfigured matches included), 422
  `INVALID_TIME_WINDOW`, 503 `MATCH_NOT_PROCESSED` when the store is missing.
- `/api/health` reports the database path relative to the repository root.

## Analytical endpoints (EXPERIMENTAL, 2026-10-10)

One frame per request (bounded). All accept `timestamp_ms`, `period`, `timebase` and
return the common envelope (`schema_version`, `match_id`, `period`,
`period_resolution`, `timestamp_ms`, `clock_ms`, `frame`, `lineage: "EXPERIMENTAL"`,
`limitations`) plus model versions. A known player who is not on the pitch at that
frame yields `status: "unavailable", reason: "player_not_tracked_at_frame"` (HTTP 200);
an unknown player ID is 404 `PLAYER_NOT_FOUND`.

| Endpoint | Payload | Unavailable reasons |
|---|---|---|
| `GET /api/matches/{id}/players/{pid}/reachability?horizon_ms=200..3000` | `xy {centre, radius_m, position, velocity}`, `facing`, `pose {variant, params, boundary[36], calibrated:false}`, `calibrated_horizon` | `incomplete_velocity_window`, `pose_missing`, `facing_unresolved` |
| `GET /api/matches/{id}/space?cell_m=2..10` | areas (attack/defence/contested m²), valued areas, `grid {x, y, owner[1/0/-1]}` | `no_team_in_possession`, `ball_untracked`, `attack_direction_unknown` |
| `GET /api/matches/{id}/players/{pid}/vision?cell_m=2..10` | `head {head_deg, spread_deg, method}`, per-player `targets[] {p_fov, occlusion_fraction, p_visible}`, `grid.p_visible` | `pose_missing`, `head_unavailable` |
| `GET /api/matches/{id}/players/{pid}/options` | `options[]` (opportunities_v1 + `p_visible`), `awareness {opportunity_exposure, awareness_gap}` | `attack_direction_unknown`; awareness `visual_access_unavailable` |
| `GET /api/matches/{id}/report` | post-match report (`post_match_report_v1`): match, lineage, coverage, descriptive claims, held-out results, case studies with the case_rule_v1 funnel, limitations, not-claimed list (spec 27) | 404 unknown match; 503 store missing |
| `GET /api/provenance` | metric/model versions, upstream revision, pose status per match, `derived_tables` (catalog of materialized tables: table, match, metric/schema/pipeline version, source revision, input fingerprint, code commit + dirty flag, row count, generated_at_utc; empty list when none are materialized; additive in 1.1), experiment records (status, commit, `not_evidence`, superseded) | — |

Definitions: `docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md`.

## Episode and insight endpoints (EXPERIMENTAL, ux_v2, 2026-10-10)

Additive. Definitions, window rules and narrative policy: `32_INSIGHT_FIRST_EXPERIENCE.md`.
Implementation: `app/episodes.py`, `app/insights.py`, router in `app/analytics_api.py`.

| Endpoint | Payload | Unavailable / errors |
|---|---|---|
| `GET /api/matches/{id}/episodes` | `episode_list_version: "episode_list_v1"`, `rule` (case_rule_v1), `funnel`, `episodes[] {episode_id, event_id, period, anchor_timestamp_ms, anchor_clock_ms, clock, subtype, defender {player_id, name, team_id}, carrier {...}, distance_m, pose {status: case_eligible/inspectable/unavailable, reason, worst_core_error_cm, orientation_confidence}, outcome {end_type, lead_to_shot, lead_to_goal}}` | `status: "unavailable"` + reason when derived tables are missing |
| `GET /api/matches/{id}/episodes/{episode_id}` | `episode_version: "episode_v1"`, `window`, `actors`, `frames[] {t, clock_ms, ball, players[[id, x, y, detected]]}`, `focal[] {t, x, y, vx, vy, speed_mps, detected, facing, reach_xy[3], reach_pose, cover_point, t_xy_s, t_pose_s, drd_s, distance_to_carrier_m, goal_side}`, `carrier_track[]`, `options[] {t, options[]}`, `events[]`, `next_action`, `summary`, `quality {pose_source: full/sample/none_in_window, ...}`, `model {versions, params, pose_experiment {experiment_id, status: pre_registered_blocked/evidence_recorded, summary}}`, `narrative {observe, understand, compare, explain, evidence}`, `limitations`, `lineage` | 404 `EPISODE_NOT_FOUND`; 404 unknown match |
| `GET /api/matches/{id}/episodes/{episode_id}/pose?player_id=` | `samples[] {timestamp_ms, skeleton, pose {...}}` (measured only, window-bounded) | 404 `EPISODE_NOT_FOUND` / `PLAYER_NOT_FOUND` |
| `GET /api/insights` | `insights_version: "insights_v1"`, `rule: "insight_rule_v2"` (curation, spec 32 §3), `cards[]` | cards built from what exists; a missing store yields only experiment-record cards |
