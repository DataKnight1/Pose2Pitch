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

## Team playback delivery

The segment route serializes each bounded payload once with the pinned
`orjson` library in its request worker. Large responses use gzip level 1
when accepted. This keeps JSON conversion and compression off the server
event loop while the analyst requests a different frame or model.

Local checks on 2026-12-12 used FastAPI TestClient with `timebase=playback`,
`start_ms=300000`, `duration_ms=4000` and `include_pose=true`. Each pair
decoded to identical values. These are two sample windows. The compression
ratio varies with missingness and the number of measured joints.

| Match | Tracking frames | Pose entries including empty rows | JSON bytes | Gzip bytes |
|---|---:|---:|---:|---:|
| 1925299 | 41 | 3,616 | 2,876,945 | 812,205 |
| 1996435 | 41 | 3,390 | 1,039,887 | 22,679 |

The fixture regression in `tests/test_integration_pipeline.py` compares
decoded values to the service result and exercises explicit gzip refusal.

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

## Measured Defensive Twin workspace

The full-store Chromium run opened the initial workspace in 1.92 s after visiting
Discover and passed the seven interaction groups, including the 375 px measured
projection with WebGL disabled. This is one local run. A separate run during other
local work took 6.05 s. The snapshot cache holds 24 response documents keyed by
store modification time and query. The physical-device and endpoint P95 targets
still need dedicated sampling.

## Start-up and repeat launches (2026-12-13)

Measured on the same laptop with the full store already built. One run each.

| Step | Before | After |
|---|---:|---:|
| `RUN_DEFENSIVE_TWIN.bat` until the server starts, nothing changed | 48 s | 0.5 s |
| Server start until the body load of both matches is ready | 21 s | 2.6 s |
| Episode list of one match, repeated request | 1.1 to 2.3 s | 0.3 s |

- The launcher skips its setup while `scripts/launch_ready.py --check` finds the stamp of
  the last full setup current. Most of the 48 s was the dependency check (about 9 s),
  rebuilding the database indexes (15 s) and preparing the local photos (11 s).
- The threat surface, body load and live data are saved under `data/cache/layers/`,
  keyed by store version and a fingerprint of the application code and settings. The
  first start after a change still computes them (about 8 s of body load per match).
- The episode list is kept in memory per store version and computed during warm-up.
- Playback draws at most once every 13 ms: every frame on a 60 Hz screen, every second
  frame on a 120 or 144 Hz screen. This halves the graphics work on the laptop's 144 Hz
  panel. The browser still reports its own frame rate, so the frame times below do not
  change.
- In Firefox on the Intel graphics, the pitch was playable 1.0 s after choosing Match
  and playback frames had a median of 6.9 ms. One run, before the drawing limit.
- A 30-second playback window with pose is 10.8 MB of uncompressed JSON (1.3 MB with
  gzip). It is requested in 8-second pieces of about 1.5 MB. Compression and a smaller
  format are not done.

## Match page with the models in play (2026-12-13, evening)

`verify_arena.py --gpu` after P9-19: 1925299 median 7 ms, P95 14.1 ms, longest 236 ms;
1996435 median 7 ms, P95 20.6 ms, longest 77 ms. Writing a data attribute on every frame
had raised the P95 to 21 ms on 1925299; it is now written only on change (P95 14 ms with
the marks on and off). Repeated six-second windows on this laptop then varied between a
P95 of 7 and 28 ms, with single frames up to 1.2 s, whether the pass arcs and reach ring
were on or off. No steady cost of the marks could be separated from that noise; the
laptop was short of memory and running other work during the runs.

## Measured match page (2026-12-13)

Same command and laptop as the section below, with the layers and live data of
[ADR-0011](adr/0011-one-match-page-with-layers.md). One local run per match.

| Match | Median frame | P95 frame | Longest frame |
|---|---:|---:|---:|
| 1925299 | 7.0 ms | 14.0 ms | 257.0 ms |
| 1996435 | 7.0 ms | 13.9 ms | 48.5 ms |

The software renderer used by the automated checks draws about 10 frames a second, at a
lowered resolution.

## Measured match page before ADR-0011 (2026-12-12)

`python scripts/verify_arena.py --gpu` on the full store, at 1440 × 900 on one
Windows laptop with Intel UHD graphics. This is one local run per match.

| Match | Choice on Discover to first 3D sample | Median frame | P95 frame | Longest frame |
|---|---:|---:|---:|---:|
| 1925299 | 1.56 s | 6.9 ms | 7.1 ms | 42.9 ms |
| 1996435 | 1.35 s | 6.9 ms | 13.7 ms | 48.7 ms |

Frame times cover six seconds of playback. Cold browser starts with a direct link took
2.1 to 8.3 s in repeated runs. Phones and headsets have not been measured.
