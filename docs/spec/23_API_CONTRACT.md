# API Contract Specification

The implemented interface is read-only and uses `GET /api/...`. There is no
`/api/v1` interface. See the [route and parameter reference](../../wiki/API-Reference.md),
the [reader contract](29_SKILLCORNER_READERS.md), and the
[archived design](../archive/23_ORIGINAL_API_DESIGN.md).

## Response conventions

- The payload is route-specific, not wrapped in a universal envelope. Health,
  match listing and reader files do not declare a shared `schema_version`.
  Performance review reports `1.0`; the versioned playback and analytics routes
  describe their schema or contract in their own payload. Consumers should
  use the route-specific version fields.
- Match requests are scoped to configured matches. Playback windows are bounded.
  Missing data stays null or produces an explicit unavailable status; the signal is
  not filled with a default.
- Reader files are restricted to the configured match and the four fixed kinds:
  metadata, tracking, events and phases. There is no generic path or file endpoint.

## Error model

Domain errors include `detail` and an `error` object with `code`, `message` and `details`.

| HTTP | Code | When |
|---|---|---|
| 404 or 503 | `MATCH_NOT_PROCESSED` | Match unavailable or processed store missing |
| 404 | `PLAYER_NOT_FOUND` | Player unknown to the match |
| 404 | `EPISODE_NOT_FOUND` | Episode unknown to the match |
| 422 | `INVALID_TIME_WINDOW` | A validly typed request cannot be resolved on the match clock |

FastAPI parameter validation returns its own HTTP 422 `detail` list.
Reader 404 responses return `detail` only. Neither has a domain error code.

## Playback and match metadata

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
- `/api/health` reports store status; do not rely on machine-specific paths.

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
