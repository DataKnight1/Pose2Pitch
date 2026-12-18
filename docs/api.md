# API reference

FastAPI serves the web app and a read-only JSON API from the processed DuckDB store. Core and match-data routes are in `pose2pitch/api/server.py`, analytical routes in `pose2pitch/api/analytics.py`, the match-page layers in `pose2pitch/api/live.py` and the Defensive Twin routes in `pose2pitch/api/twin.py`.

## Start the server

```bash
python -m pose2pitch                     # http://127.0.0.1:8000
python -m pose2pitch --port 8001 --open  # another port, and open a browser
```

`--host` and `--port` default to `server.host` (`127.0.0.1`) and `server.port` (`8000`) in `config/settings.json`. On start-up the server precomputes the match layers and the curated tactical-board episodes in the background; a failure there is only logged. If the processed store is absent, match routes answer 503, while health, provenance and recorded research can still report availability.

FastAPI's interactive documentation is on: Swagger UI at `/docs`, ReDoc at `/redoc` and the OpenAPI schema at `/openapi.json`. The JSON routes declare no response models, so those pages list paths and parameters but not response bodies; this page and [methods and metrics](methods-and-metrics.md) describe the bodies.

The server has no authentication and binds to `127.0.0.1` by default. Do not expose it to a network.

## Conventions

Every route is `GET`. `{match_id}` and `{player_id}` are SkillCorner integer ids; `{episode_id}` is a Dynamic Events `event_id`. The time parameters are shared:

| Parameter | Values | Meaning |
|---|---|---|
| `timestamp_ms`, `start_ms`, `center_ms` | integer, 0 or more | Match-clock milliseconds, or playback-clock milliseconds with `timebase=playback` |
| `period` | 1 to 5, optional | Without it the server picks the only period containing the time, else the earliest one, else the nearest |
| `timebase` | `match` (default) or `playback` | Which clock the time parameter is on |

Point-in-time responses report `period` and `period_resolution` (`explicit`, `unique`, `playback_clock`, `ambiguous_earliest` or `nearest_period`). Frames, points and events carry the derived playback clock `clock_ms`. Missing data is `null` or an explicit `status: "unavailable"` with a `reason`, returned with HTTP 200.

## Core match data

| Path | Parameters | Returns |
|---|---|---|
| `/api/health` | none | `status`, `database_exists`, `database` (store path relative to the repository), `project` |
| `/api/matches` | none | The configured matches in the store: ids, team ids and names, score, pitch size, source kind |
| `/api/matches/{match_id}/meta` | none | Teams, players, periods (bounds, frames, clock offsets, attacking side per team), clock bounds, first pose time, pose source |
| `/api/matches/{match_id}/context` | `timestamp_ms` (required), `period`, `timebase` | The nearest Dynamic Events of that period and the phase of play at the nearest tracking frame |
| `/api/matches/{match_id}/segment` | `start_ms` (default 0), `duration_ms` (1000 to 120000, default 30000), `include_pose` (default false), `timebase`, `period` | Tracking frames with players and ball; with `include_pose=true` also measured pose samples with a 240 ms guard each side. Gzip-encoded when the client accepts it |
| `/api/matches/{match_id}/events` | `period`, `event_type`, `player_id`, `clock_ms`, `offset`, `limit` (1 to 100, default 24) | Paginated Dynamic Events from the processed store |
| `/api/matches/{match_id}/players/{player_id}/snapshot` | `timestamp_ms` (required), `period`, `timebase` | One player at the nearest tracking frame: tracking, ball, pose, facing (`facing_v2`), context distances and goal side, readiness score (`drs_v0_3`, experimental) and metric versions |
| `/api/matches/{match_id}/players/{player_id}/timeline` | `center_ms` (required), `window_ms` (5000 to 120000, default 30000), `period`, `timebase` | One player's time series around a centre time |
| `/api/matches/{match_id}/performance-review` | none | Whole-match physical-demand review (descriptive, non-medical) |
| `/api/matches/{match_id}/players/{player_id}/running-posture` | none | The most common measured running postures of one player |
| `/` | none | The web app (`web/index.html`) |
| `/css/...`, `/js/...`, `/assets/...` | none | Static files, served with `Cache-Control: no-cache` |

## Analytics (experimental)

One frame or one window per request. Every response carries lineage, versions and limitations.

| Path | Parameters | Returns |
|---|---|---|
| `/api/matches/{match_id}/players/{player_id}/reachability` | `timestamp_ms` (required), `period`, `timebase`, `horizon_ms` (200 to 3000, default 1000) | The XY reachable disk and, with resolved facing, the pose region (`reach_xy_v1`, `reach_pose_v1`) |
| `/api/matches/{match_id}/space` | `timestamp_ms` (required), `period`, `timebase`, `cell_m` (2 to 10, default 3) | Accessible and valued space of both teams on a grid (`interception_v1`) |
| `/api/matches/{match_id}/players/{player_id}/vision` | `timestamp_ms` (required), `period`, `timebase`, `cell_m` | Geometric visual access from head geometry (`visual_access_v1`); not gaze |
| `/api/matches/{match_id}/players/{player_id}/options` | `timestamp_ms` (required), `period`, `timebase` | Outcome-independent passing options of the player on the ball, with visual access |
| `/api/matches/{match_id}/report` | none | Post-match report (`post_match_report_v1`) |
| `/api/matches/{match_id}/episodes` | none | Engagement episodes with pose status and outcome (`episode_list_v1`) |
| `/api/matches/{match_id}/episodes/{episode_id}` | none | One duel bundle for the tactical board (`episode_v1`) |
| `/api/matches/{match_id}/episodes/{episode_id}/pose` | `player_id` (required) | Measured skeletons of one player in the episode window |
| `/api/insights` | none | Curated findings (`insights_v1`) |
| `/api/provenance` | none | Metric and model versions, the upstream revision, pose status per match, the derived-table catalogue and the recorded experiments |

## Match-page layers

| Path | Parameters | Returns |
|---|---|---|
| `/api/threat-surface` | none | The smoothed SkillCorner threat value per pitch cell for a left-to-right attack (`threat_surface_v1`) |
| `/api/matches/{match_id}/pitch-control` | `start_clock_ms` (required), `duration_ms` (400 to 20000, default 8000), `step_ms` (200 to 2000 in multiples of 100, default 400) | Who controls each cell first, per sample of a playback window (`pitch_control_v1`, experimental) |
| `/api/matches/{match_id}/body-load` | none | Potential-risk actions and their limb (`body_load_v1`, experimental, non-medical) |
| `/api/matches/{match_id}/live` | none | Events and running totals that the live drawer folds up to the playhead (`live_match_v1`) |
| `/api/matches/{match_id}/passes` | none | Every pass with SkillCorner's threat value, for the pass arcs (`pass_threat_v2`) |
| `/api/matches/{match_id}/duel-clusters` | none | Groups of similar duels and each duel's closest neighbours (`duel_clusters_v1`) |
| `/api/models` | none | Each model of the match page with its evidence level and recorded numbers (`model_register_v1`) |

Whole-match documents are cached on disk under `data/cache/` (gitignored, disposable). The cache key includes the store version and a hash of the code and settings, so a document computed by older code is never served.

## Defensive Twin

| Path | Parameters | Returns |
|---|---|---|
| `/api/matches/{match_id}/defensive-twin` | `period` and `timestamp_ms` (required), `horizon_ms` (default 1000; 300, 500, 1000, 1500 or 2000), `player_id`, `target_player_id`, `cell_m` (2 to 8, default 3) | A snapshot bounded to one tracking sample: actors, ball, selected player, pose, readiness, spatial layers, visual access, tactical context and the observed movement overlay |
| `/api/matches/{match_id}/defensive-twin/episodes` | `event_type`, `anatomy` (default false) | Recorded on-ball engagements, off-ball runs and defensive phases on the match clock; `anatomy=true` keeps engagements with enough measured pose |
| `/api/defensive-twin/research` | none | The recorded full-data engagement study and the spatial evaluation, or an unavailable status with a reason when the records are missing or not from a clean full-data run |

## Errors

Errors use a stable envelope. `detail` is kept for simple clients.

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

| HTTP | Code | When |
|---|---|---|
| 404 | `MATCH_NOT_PROCESSED` | The match id is not configured, or is configured but not in the store |
| 404 | `PLAYER_NOT_FOUND` | The player id is not in the match |
| 404 | `EPISODE_NOT_FOUND` | The episode id is not an episode of the match |
| 422 | `INVALID_TIME_WINDOW` | Invalid time, period, timebase or window, or a service-level validation failure |
| 422 | `INVALID_PARAMETER` | Another path or query argument failed type or range validation; the field names are in `error.details.fields`, and rejected inputs are not echoed |
| 503 | `MATCH_NOT_PROCESSED` | The processed store file does not exist; the message does not reveal local paths |

## Rules

- **Read-only.** There are only `GET` routes and the store is opened read-only. The API never writes to the store or to `data/raw/`; its only write is a disposable cache under `data/cache/`.
- **Configured matches only.** Every match route checks the id against `matches` in `config/settings.json`; any other id is a 404.
- **No raw files.** Tracking and events are served from processed rows. There is no raw-file download, directory listing or upload endpoint.
- **Bounded requests.** A segment is at most 120 s, a timeline 5 to 120 s, a control window at most 20 s, and each analytical request covers one frame.
- **Null means unavailable.** Nothing is filled with a default: a missing value is `null` or an explicit unavailable state with a reason.
- **Lineage travels with the data.** Responses carry schema and metric or model versions, a `lineage` label where required (`EXPERIMENTAL` on analytical endpoints), limitations on experimental payloads and the pose source (`full`, `sample` or `unavailable`, with hash and verification).
- **Contract changes.** A change to a response schema or a metric definition updates this documentation and adds or changes tests in the same change.
