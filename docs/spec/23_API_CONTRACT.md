# API contract

Pose2Pitch provides read-only GET routes in `app/server.py`, `app/analytics_api.py`,
`app/live_api.py` and `app/twin_api.py`. The table below describes the core JSON routes. The
[interactive reference](http://127.0.0.1:8000/docs) lists typed query parameters
when the server runs on its default port. The API reads the processed DuckDB
store. It has no endpoint for downloading raw files.

## Core routes

The path variables `{id}` and `{pid}` are original SkillCorner match and player
IDs. The match list is an array. Other endpoints return objects whose version
and lineage fields depend on the payload. Unknown measurements stay null or
carry an explicit unavailable status.

| Path | Parameters and response |
|---|---|
| `/api/health` | Liveness, project, `database_exists` and repository-relative database path (basename outside the repository). File presence alone does not establish readiness. |
| `/api/matches` | Configured, processed `skillcorner` matches with team IDs, names, final score, date and pitch dimensions. Synthetic rows are excluded. |
| `/api/matches/{id}/meta` | Teams, players, pitch, `periods[]` with frame and clock bounds, attack directions, first pose time and `pose_source` with availability and provenance. |
| `/api/matches/{id}/segment` | Tracking frames, player ID, XY, detection state, speed, ball and per-period windows. `start_ms` defaults to 0 and `duration_ms` to 30000 (1000–120000). Set `include_pose=true` to add `pose_schema_version: "1"` and measured `pose_samples`. |
| `/api/matches/{id}/events` | Paginated Dynamic Events filtered by period, type, player or playback clock. See [match data pages](29_MATCH_DATA_PAGES.md). |
| `/api/matches/{id}/context` | Requires `timestamp_ms`. Returns nearby events with source IDs, pitch-oriented coordinates and the phase of play for the selected period. |
| `/api/matches/{id}/players/{pid}/snapshot` | Requires `timestamp_ms`. Returns tracking, pose and skeleton ages, velocity, goal and attacker context, facing status and experimental DRS with metric versions. |
| `/api/matches/{id}/players/{pid}/timeline` | Requires `center_ms`. Returns measured pose samples over the preceding `window_ms` (5000–120000, default 30000) in a single period. |
| `/api/matches/{id}/performance-review` | Additive `demand_metric_version=demand_samples_v1`, `thresholds.demand_mps2=3.5`, player `demand_accel_count` and `demand_decel_count` (nullable integers, strict >+3.5 and <−3.5). Whole-match physical demand, pose coverage, team summaries, thresholds and experimental monitoring flags. [Spec 28](28_DEMO_PERFORMANCE_RISK_MODEL.md) defines the non-medical interpretation of the legacy `demo_risk_score` field. |
| `/api/matches/{id}/players/{pid}/running-posture` | DERIVED `running_posture_v1` (spec 28). Returns match_id, player_id, metric_version, lineage and bands keyed by hsr and sprint. Each has integer steps, usable, count and nullable example. Example includes period, timestamp_ms (tracking), pose_timestamp_ms, lean_bin_deg and bend_bin_deg (lower bounds), pose_confidence and nullable measured skeleton in metres. Unknown player returns 404. |

## Time, quality and transport

- Segment, snapshot, timeline and context accept `timebase=match|playback`.
  With the default match clock, pass `period` (1–5) to disambiguate overlapping
  match times. A segment may span multiple periods. Every frame retains its
  original `period` and `timestamp_ms`. Point queries include `period_resolution`.
- With `timebase=playback`, the time argument is the derived `clock_ms`.
  [ADR-0004](adr/0004-period-aware-playback-clock.md) defines the conversion.
- [Team pose playback](30_TEAM_POSE_PLAYBACK.md) defines timing tolerances and
  the distinction between measured, interpolated and missing samples.
  [Spec 08](08_POSE_ANALYTICS.md) defines facing uncertainty.
- Segment responses of at least 4096 bytes can use gzip when explicitly
  accepted. Responses include `Vary: Accept-Encoding`. Decoded values and nulls
  are identical under both encodings.
- When caching model responses, key by request, store revision and relevant
  model versions. Invalidate after a store rebuild or a version change.

## Errors

An expected request or store failure includes a stable code, a message and a
`detail` string for existing clients. Type and range validation now uses the
same envelope. The first rejected field is named in the message. An optional
`details.fields` array lists invalid parameters without repeating input values.
The OpenAPI description for HTTP 422 uses the same `ErrorEnvelope` shape.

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

| HTTP | Code | Meaning |
|---|---|---|
| 404 | `MATCH_NOT_PROCESSED`, `PLAYER_NOT_FOUND`, `EPISODE_NOT_FOUND` | Unknown entity or unprocessed match. |
| 422 | `INVALID_TIME_WINDOW` | Invalid time, period or window. This also covers existing service-level validation errors. |
| 422 | `INVALID_PARAMETER` | Another path or query parameter failed type or range validation. |
| 503 | `MATCH_NOT_PROCESSED` | Processed store missing. The response omits the absolute filesystem path. |

## Match layers

Definitions and limits are in [spec 34](34_MATCH_LAYERS.md). Every document carries its
`metric_version` and `lineage`. Times are on the playback clock (`clock_ms`).

| Path | Parameters and response |
|---|---|
| `/api/threat-surface` | Grid size, sample count, the highest value and one value per square for a left-to-right attack. Squares with too few options are null. |
| `/api/matches/{id}/pitch-control` | Requires `start_clock_ms`. `duration_ms` is 400–20000 (default 8000) and `step_ms` 200–2000 in steps of 100 (default 400). One sample per step with the team in possession, the attack direction and whole percentages, or nulls when control is undefined. Additive `reachable` is a boolean per square (either team can arrive within six seconds), null when the grid is unavailable. |
| `/api/matches/{id}/body-load` | Every potential-risk action with player, kind, level, start, end and peak, limbs, knee flexion when measured, the policy and the limitations. |
| `/api/matches/{id}/live` | Dated events and running totals of possession and distance for both teams. |
| `/api/matches/{id}/passes` | Every pass as `fields` and rows: playback time, side, passer, target, outcome, SkillCorner `xthreat`, start and end in pitch metres (`pass_threat_v2`, SOURCE). |
| `/api/matches/{id}/duel-clusters` | Groups of similar duels with plain-words labels, sizes, centres and regain and shot shares, and each duel's closest neighbours (`duel_clusters_v1`, DERIVED, descriptive). |
| `/api/models` | The models of the match page with evidence level, check, limits and record, and the one-second reach parameters (`model_register_v1`). |

The server computes the whole-match documents in the background when it starts and caches
them until the store changes.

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
| `GET /api/matches/{id}/space?cell_m=2..10` | areas (attack/defence/contested m²), valued areas, `grid {x, y, owner[1/0/-1]}` | `no_team_in_possession`, `ball_untracked`, `attack_direction_unknown`, `insufficient_player_states` |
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

## Defensive Twin workspace

[Spec 33](33_DEFENSIVE_TWIN.md) defines the units, model lineage and null behavior.

| Endpoint | Contract |
|---|---|
| `GET /api/matches/{id}/defensive-twin` | Bounded analytical snapshot at required `period` and `timestamp_ms`. Optional `player_id`, `target_player_id`, `cell_m` (2–8) and `horizon_ms` (300, 500, 1000, 1500 or 2000). Supported snapshots include pose, readiness, synchronized tracking actors, tactical context, grid layers, visual access, and a separate observed-movement outcome. |
| `GET /api/matches/{id}/defensive-twin/episodes` | Source identities and period-aware clocks. `event_type` optionally selects an on-ball engagement, off-ball run, or defensive phase. Set `anatomy=true` to limit the list to on-ball engagements with measured pose and contextual readiness available. |
| `GET /api/defensive-twin/research` | Completed clean full-pose engagement metrics, reproducibility commit, and a separate `spatial_evaluation` envelope for directional coverage and visual containment. An unavailable record includes a reason. |
| `GET /api/insights` | Additive nullable `engagement_study` provides the one-second held-out contrast, eligible counts and paired intervals in metres for Discover. |
