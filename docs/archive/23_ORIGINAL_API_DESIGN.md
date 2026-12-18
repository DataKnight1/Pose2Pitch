# Original API design

Historical proposal only. The [implemented contract](../spec/23_API_CONTRACT.md) takes precedence.

## Principles

- Read-only analytics API for the competition dashboard.
- No general raw-file download endpoint. The local SkillCorner readers have a
  four-file, configured-match allowlist; that reader contract (spec 29) was retired with the readers.
- Every response includes schema/version metadata.
- Time-window APIs are bounded.
- Null means unavailable; never fabricate defaults.

Implemented team-body playback extends `/api/matches/{match_id}/segment` with
opt-in `include_pose=true`, and adds skeleton timing metadata to snapshots.
See [Team Pose Playback v1](../spec/30_TEAM_POSE_PLAYBACK.md) for fields and join tolerances.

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
