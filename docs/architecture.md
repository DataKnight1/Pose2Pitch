# Architecture

Pose2Pitch is open-source Python and vanilla JavaScript only: FastAPI, DuckDB, NumPy, and ES modules served as static files. There is no Node.js, no bundler and no build step for the application.

## Data flow

```text
SkillCorner Open Data (pinned revision, hash-verified)
        |  scripts/pipeline/download_data.py
        v
data/raw/<match_id>/            immutable source files (never committed)
        |  scripts/pipeline/process_data.py
        v
data/processed/defensive_twin.duckdb     source tables + source lineage
        |  scripts/pipeline/materialize_features.py
        v
versioned derived tables (event windows, kinematics, pose features) + lineage catalogue
        |  pose2pitch/ (pure analytics functions + read-only store queries)
        v
FastAPI (pose2pitch/api/)  ->  web/ (ES modules: cover, match page, Twin, Lab, tactical board)

pose2pitch/portal/ + scripts/portal/build_portal.py  ->  portal-dist/index.html (static viewer, GitHub Pages)
```

1. **Download.** Every file is fetched at a pinned upstream revision (`downloads.github_revision` in `config/settings.json`), never a moving branch, and verified by size and SHA-256. Tracking is checked against the Git-LFS object id, the pose archives against the upstream manifest, and small files against Git blobs where a clone is supplied. A failing file is quarantined.
2. **Process.** One transaction per match writes the source tables to DuckDB, with file hashes and a processing run for lineage. Raw files are only read, and missing values stay null.
3. **Materialise.** Versioned derived tables are built next to the source tables, each with a catalogue row describing its inputs, parameters and code state.
4. **Serve.** The API opens the store read-only and answers bounded requests (one frame, one window, one match document). Whole-match documents are cached on disk under `data/cache/`, which is gitignored and disposable; cache keys include the store version and a hash of the code.
5. **Render.** The browser loads static ES modules and draws 2D canvases and WebGL (three.js, vendored). Models are computed on the server; the browser does only selection, interpolation for display, sorting, formatting, narration and rendering.
6. **Static portal.** The same interface can be built into a single `index.html` that plays a synthetic match from a temporary database and reads private match packages locally. See [getting started](getting-started.md#offline-static-viewer).

## Package layout

```text
pose2pitch/
  config.py           repository paths and settings, loaded once from config/settings.json
  cli.py              shared command-line helpers for the scripts
  data/               store access, clocks, source contracts, derived-table storage
  body/               pose orientation, quality, biomechanics, readiness, physical demand, body load
  space/              pitch geometry, kinematics, reachability, interception, visual access, threat
  match/              episodes, live match ledger, pass threat, duels, reports, findings
  twin/               the Defensive Twin
  research/           experiment records, evaluation, model register
  api/                FastAPI application
  portal/             static portal documents and export
```

| Subpackage | Key modules |
|---|---|
| `data/` | `db` (read-only DuckDB connections, null-preserving conversion), `sync` (period-aware clocks), `contracts` (validators for every SkillCorner source family), `services` (matches, metadata, tracking windows, player state), `pose_playback` (bounded reads of measured skeletons), `derived_store` (versioned derived tables and the lineage catalogue), `event_windows`, `pose_validation`, `visual_assets` (optional presentation images, never used by analytics), `maintenance` |
| `body/` | `orientation` (facing_v2), `pose_quality`, `pose_features`, `biomechanics`, `metrics` (pose geometry and the Defensive Readiness Score), `readiness`, `running_posture`, `performance` (physical-demand review), `body_load` |
| `space/` | `pitch_geometry` (period-aware orientation, event coordinate normalisation), `kinematics`, `reachability`, `interception`, `opportunities`, `visual_access`, `spatial_intelligence`, `threat` (threat surface and pitch control), `tactical_metrics` |
| `match/` | `episodes` (duel bundles), `frame_state`, `live_match` (running ledger), `pass_threat`, `duel_clusters`, `reports` (post-match reports), `insights` (curated findings) |
| `twin/` | `defensive_twin` (bounded data access), `defensive_context`, `defensive_vision`, `twin_models` (compose posture, space and visual access), `twin_research`, `defensive_research` |
| `research/` | `experiment` (immutable run records), `evaluation` (grouped splits, block bootstrap), `anchors`, `ablation`, `choice_eval`, `decisions`, `model_register` |
| `api/` | `server` (app, core routes, error model), `analytics` (experimental analytical routes), `live` (match-page layers), `twin` (Defensive Twin routes) |
| `portal/` | `documents` (indexed, individually compressed read-only documents), `export` (precomputed windows and analytical records) |

`python -m pose2pitch` starts the server. The remaining top-level folders are:

| Folder | Role |
|---|---|
| `scripts/pipeline/` | download, process, validate, materialise, audits, bootstrap, launch check and asset preparation |
| `scripts/research/` | `run_pose_evidence.py`, one runner per experiment, post-hoc analyses and `build_reports.py` |
| `scripts/portal/` | `build_portal.py`, `export_portal.py` and the synthetic simulation |
| `scripts/checks/` | `verify_*.py` live browser checks against a running server |
| `web/` | the static frontend (`index.html`, `css/`, `js/`, vendored three.js and icons, portal shell) |
| `tools/` | quality gates used by CI |
| `tests/` | unit, contract, integration, scientific and browser tests on synthetic fixtures |
| `config/settings.json` | matches, pinned revision, processing and research constants |
| `outputs/` | gitignored results of the research pipeline |

## Clocks and synchronisation

- The canonical key is **`(match_id, period, timestamp_ms)`**. `timestamp_ms` is the SkillCorner match clock; period 2 restarts at 45:00 while period 1 runs on into stoppage time, so `timestamp_ms` repeats across periods and is never a key on its own.
- **Tracking is 10 Hz and pose is 25 Hz.** They are joined through timestamps with an explicit rate conversion, never by assuming frame ids match. The two grids coincide every 200 ms. Where a decision needs the 25 Hz sample nearest to a 10 Hz frame, the nearest pose observation within a stated tolerance is used (for example 20 ms for the pass-choice experiment, 39 ms for the Defensive Twin snapshot); nothing is interpolated across gaps.
- A **derived playback clock** gives the browser one scalar timeline: `clock_ms = timestamp_ms + offset_ms[period]`, with offset 0 for period 1 and offsets that are multiples of 200 ms afterwards, computed from observed tracking bounds. It is never stored over a source column.
- The API accepts `period` and `timebase=match|playback`. Responses carry `period`, `clock_ms` and `period_resolution` (`explicit`, `unique`, `playback_clock`, `ambiguous_earliest` or `nearest_period`) so a request that omits the period in an overlap window is flagged.
- Events and phases of play join tracking on the globally unique 10 Hz `frame` and keep their own `period`. Event coordinates are attack-normalised at source and are turned back with the row's `attacking_side`.
- Rows with no source period (before kick-off, the half-time gap) keep a null period and timestamp; nothing is computed from `frame x 100`.

## Lineage labels

Every stored column and every shown value carries one of four labels:

| Label | Meaning |
|---|---|
| `SOURCE` | Copied from SkillCorner |
| `NORMALIZED` | Type, unit or time normalisation only |
| `DERIVED` | A deterministic derived feature (geometry; not necessarily validated) |
| `EXPERIMENTAL` | An unvalidated research metric or heuristic |

Derived metrics are deterministic and versioned (`metric_version`), carry a quality or confidence field where relevant, and never overwrite source columns. The interface labels observed, derived, estimated and unavailable values differently, and labels the Defensive Readiness Score as experimental. See [data](data.md) and [methods and metrics](methods-and-metrics.md).

## Design decisions

- **Plain stack.** Python, DuckDB and static ES modules keep the project open-source, installable with `pip` and free of a build step. The frontend files are served with `Cache-Control: no-cache` so a browser never mixes old and new modules.
- **Period-aware keys and one playback clock.** Keying on `(period, timestamp_ms)` and deriving the clock avoids merging stoppage-time and second-half players into one frame. The alternative of rewriting `timestamp_ms` to be monotonic was rejected because it would silently change a normalised source field.
- **Conservative facing.** A shoulder or hip line gives only a lateral axis, so forward has a 180-degree ambiguity. `facing_v2` resolves it only when independent signals agree (shoulder chirality, hip chirality and a label-free head direction), and returns a status with reasons otherwise. The ball and the movement direction are never used to choose the sign, because that would make the readiness score and the movement experiments circular.
- **Versioned derived tables in the store.** Derived tables live in the same DuckDB file as the source tables, with `metric_version` and `pipeline_version` on each row and one catalogue row per table, match and version. An input fingerprint makes materialisation idempotent; changed inputs under the same version fail with `VersionConflict` unless `--replace` is given, and reprocessing a match drops its derived rows. Parquet is an export format only.
- **Readiness core and context are separate.** The Defensive Readiness Score core uses tracking and pose only. A score that adds event pressure is a separate, named variant that must not be evaluated against outcomes reusing the same pressure field. Confidence is reported beside the score, never weighted into it.
- **Defensive Twin on demand.** Posture, directional reach and visual access change with player, clock, target and horizon, so bounded snapshots are computed from the read-only store instead of storing dense player-by-cell grids. Missing inputs make a layer unavailable, with a reason, instead of falling back silently.
- **One match page with layers.** The cover, the pitch and the models share one page and one clock. Models are layers on the moving match; detailed tools open over the paused pitch and return to the same camera, layers and time.
- **Match data inside the app.** Tracking samples and events are served by the app on the same clock, with no raw-file downloads and no separate viewers.
- **Honest displays for coaches.** The interface separates the recorded play, a model estimate and the coaching question. Head direction is shown as geometry and cannot establish gaze, perception, intent or the quality of a scan. Squares that nobody can reach are left empty instead of showing an unsupported 50 % fallback.
- **Read-only API, private data stays private.** Every route is a `GET`, the store opens read-only, only configured matches are served, and there is no raw-file endpoint. The static portal reads private match packages locally and caches only the public application; the public site holds synthetic data and aggregate research summaries.
