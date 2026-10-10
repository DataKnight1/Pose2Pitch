# Performance Budget

The project processes large pose data but only two matches. Prefer predictable local performance over distributed complexity.

## Offline pipeline targets

Targets are engineering goals, not competition requirements:

- stream pose with bounded memory;
- avoid full-match Python object materialization;
- batch inserts into the DuckDB store, and filter large tables before aggregation (the
  full-archive anchor query is an example);
- incremental rebuild by pipeline stage/version (derived tables are skipped when up to date);
- log throughput and peak RSS.

## API targets

After preprocessing on a typical developer laptop:

- match metadata: P95 < 100 ms;
- single-frame endpoint: P95 < 150 ms;
- 30-second single-player metric window: P95 < 300 ms;
- event list: P95 < 300 ms.

If targets are missed, profile before adding infrastructure.

## Frontend targets

- initial shell first meaningful render < 2 s excluding backend preprocessing;
- processed match interactive < 5 s after page load on local setup;
- 3D playback target 25 FPS or better;
- no per-joint DOM or object churn per frame when a typed buffer or object transform is sufficient (`pose-buffer.js`).

## Payload budgets

- use compact frame responses;
- request one selected player's full joints by default;
- batch/window time-series queries;
- never return an entire match's joint observations in one JSON response.

## Degradation strategy

If 3D performance degrades:

1. reduce non-selected player geometry complexity;
2. render full skeleton only for selected player;
3. cap trails;
4. precompute orientation vectors;
5. use binary/Arrow transport if justified;
6. preserve analytical values before visual effects.

## Measured (2026-10-10, 4-core Linux container, real-data store)

| Path | Before | After |
|---|---|---|
| anchor query for experiments (440k rows) | 117 s | 1.6 s (target time materialized for a hash join) |
| `/api/matches/{id}/space` (3 m cells, 22 players) | 7.8 s | 0.29 s (single vectorized bisection) |
| `/reachability`, `/vision`, `/options` | — | 0.09 / 0.10 / 0.28 s |
| materialize `player_kinematics_10hz` (≈1 M rows / match, SQL) | — | 1.3–1.5 s |
| materialize `event_window` (≈3.5 k rows / match) | — | 0.1 s |
| materialize `pose_features_25hz` (official sample, 9,888 observations) | — | 2.2 s (≈0.22 ms / observation; a full match is an *estimated* 10–15 min, not yet measured) |

Analytical endpoints have their own budget (P95 < 0.5 s per frame) and are requested
only on demand (Analysis tab button / layer change), never per animation frame.

## Measured: insight-first experience (ux_v2, 2026-10-10, same container)

| Path | Result |
|---|---|
| `GET /api/matches/{id}/episodes` (936 anchors, case_rule_v1 funnel) | 0.28 s cold; candidates cached per store version |
| Episode bundle, tracking only (≈130 frames, options every 0.5 s) | 0.6 s cold (was ≈4.5 s before `passing_options_many` batched ≈660 scans into one); 65 ms from the disk cache |
| Episode bundle with pose (≈123 pose-conditioned boundaries) | 2.8 s cold; pre-warmed at server start for curated episodes; 70–80 ms warm |
| `GET /api/insights` (12 cards, light bundles) | 1.3 s cold |
| Episode pose (309 measured skeletons, 3D inspector, lazy) | 0.5–0.8 s |
| Studio playback (Observe, 1440 px, headless Chromium) | 60 fps; the render loop makes no network request |
| Insight card → episode visible | 0.9 s |

Bundles are cached in memory and on disk (`data/cache/episodes/`, disposable), keyed by
store version and a fingerprint of the analytical code loaded by the server process.
