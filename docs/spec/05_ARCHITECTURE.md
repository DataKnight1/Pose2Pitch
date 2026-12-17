# Technical Architecture (as built)

This document describes the system that ships. The decision to build it this way, and
the original design it replaced (React/TypeScript, a `src/` package, a Parquet feature
store, `uv`/`pnpm`), are recorded in
[ADR-0006](adr/0006-as-built-architecture.md). Derived tables follow
[ADR-0007](adr/0007-versioned-derived-tables.md), and time keys follow
[ADR-0004](adr/0004-period-aware-playback-clock.md).

## Style

The pipeline is local-first. Each step leaves an inspectable artefact:

- official files are downloaded and verified into `data/raw/`;
- they are streamed into **one DuckDB file**;
- versioned derived tables are materialized into the same file;
- a small **FastAPI** service serves bounded JSON windows, and serves the frontend as
  static **vanilla ES modules** (no build step, no Node/npm);
- experiments and reports read the same store and write immutable records.

Heavy computation happens offline or per bounded request. The browser only presents
values and makes display-only transforms.

```mermaid
flowchart LR
  A[SkillCorner opendata\npinned revision] --> B[scripts/download_data.py\nverify LFS oid / blob / manifest]
  H[SkillCorner bodypose archives] --> B
  B --> R[(data/raw/&lt;match_id&gt;/)]
  R --> P[scripts/process_data.py\nstreaming ingest + contracts]
  P --> S[(data/processed/defensive_twin.duckdb)]
  S --> M[scripts/materialize_features.py\nderived tables + lineage catalog]
  M --> S
  S --> V[scripts/validate_data.py]
  S --> API[app/server.py FastAPI]
  API --> W[web/ static ES modules\nInsights · Match Studio · Research Lab]
  S --> X[scripts/experiments/*\nExperimentRun]
  X --> E[(experiments/&lt;id&gt;/)]
  E --> API
  S --> RP[scripts/build_reports.py]
  RP --> AR[(artifacts/reports/)]
```

## Python modules (`app/`)

The modules are flat, in three layers. Lower layers never import higher ones.

**1. Pure analytics** (no I/O; unit-tested with synthetic inputs):

| Module | Responsibility |
|---|---|
| `sync.py` | period-aware clocks, playback clock (ADR-0004), 10 Hz ↔ 25 Hz conversion |
| `pitch_geometry.py` | attacking direction per period, Dynamic Events coordinate normalization |
| `kinematics.py` | causal velocity and acceleration from 10 Hz tracking (`kinematics_v1`) |
| `orientation.py` | facing_v2 resolver (ADR-0005) |
| `pose_quality.py`, `pose_features.py` | skeleton quality; orientation and posture features with quality metadata |
| `metrics.py`, `performance.py` | pose geometry helpers, DRS v0.3, physical-demand review layer |
| `reachability.py`, `interception.py` | XY and pose-conditioned reachability, interception, accessible space |
| `visual_access.py`, `opportunities.py`, `tactical_metrics.py` | visual access, passing opportunities, post-match metrics (spec 31) |
| `evaluation.py`, `ablation.py` | grouped splits, block bootstrap, conditional logit, ablation analyses |
| `contracts.py` | source contracts for every SkillCorner source family |
| `visual_assets.py` | presentation identity matching (never used analytically) |

**2. Store access** (DuckDB queries over the processed store):

| Module | Responsibility |
|---|---|
| `config.py`, `db.py` | `config/settings.json`, store path, read-only connections |
| `derived_store.py` | derived-table registry, idempotent materialization, lineage catalog, Parquet export |
| `event_windows.py`, `anchors.py`, `decisions.py`, `frame_state.py` | event windows, experiment anchors, pass decisions, one-frame state |
| `pose_playback.py` | bounded reads of measured skeletons with their uncertainty |
| `services.py` | match metadata, tracking segments, player snapshots and timelines, event context |
| `episodes.py`, `insights.py`, `reports.py` | Match Studio episodes, Insights cards, post-match reports |
| `experiment.py` | `ExperimentRun` records, git state and the evidence-run rule |

**3. HTTP** (FastAPI):

| Module | Responsibility |
|---|---|
| `server.py` | app, static mounts (`/css`, `/js`, `/assets`, sent with `Cache-Control: no-cache`), core `/api` routes, stable error model, `python -m app.server` |
| `analytics_api.py` | analytical, episode, insight, report and provenance routes |

`maintenance.py` holds narrow clean-up operations for previously generated local
fixtures.

## Command-line tools

- **`scripts/`** holds the pipeline and audit entry points: `bootstrap.py`,
  `download_data.py`, `process_data.py`, `materialize_features.py`,
  `validate_data.py`, `build_reports.py`, `prepare_assets.py`, `audit_sources.py`,
  `audit_pose_retention.py`, `backfill_pose_lineage.py` and `run_pose_evidence.py`.
  `common.py` and `pose_validation.py` are shared helpers.
- **`scripts/verify_*.py`** run live browser checks against a running server.
- **`scripts/experiments/`** holds one runner per experiment, plus the post-hoc
  scripts.
- **`tools/`** holds the CI gates: `repo_hygiene.py`, `release_check.py`,
  `task_register.py`, `check_docs.py` and `js_style.py` (JavaScript descriptions and
  line length, run by the test suite).

## Frontend (`web/`)

`index.html` loads `js/main.js` as an ES module. Third-party code is vendored in
`js/vendor/`: Three.js, OrbitControls and Lucide, with their licences. With no build step
and no hashed file names, the server sends the page and every static file with
`Cache-Control: no-cache`: the browser revalidates each file (an unchanged one answers 304)
and never mixes cached and updated modules (`tests/test_static_cache.py`).

| Area | Modules |
|---|---|
| Shell and routing | `main.js` (navigation and routes; the Lab workspace `app.js` loads lazily), `router.js` (pure hash routes), `api.js` (fetch wrappers) |
| Match page | `arena.js` (page and playback), `descent.js` (scroll flight), `match3d.js` (3D scene and cameras), `pitch-layers.js` and `control-feed.js` (squares), `body-load.js` (limb signal), `live-stats.js` (drawer), `arena-map.js` (2D), `arena-analysis.js` |
| Findings | `insights.js` |
| Match Studio | `studio.js`, `studio-pitch.js` (2D renderer, motion_v1), `studio-chart.js` (SVG charts) |
| Research Lab | `lab.js`, `match-data.js` (Tracking and Events), `app.js` (full-match workspace), `panels.js`, `workspace.js`, `pitch.js`, `match3d.js`, `measured-body.js`, `pose.js`, `pose3d.js`, `pose-buffer.js`, `playback.js`, `charts.js`, `analysis.js`, `identity.js` |
| Styles | `css/tokens.css`, `css/shell.css` (navigation), `css/home.css` (cover and findings), `css/arena.css` (pitch, layers, live data), `css/workspace.css`, `css/ux.css`, `css/app.css`, `css/match-data.css` |
| Optional assets | `assets/teams/<team_id>/` placeholders; local photos and logos are gitignored (AGENTS.md §1) |

## Storage

| Location | Contents | In Git |
|---|---|---|
| `data/raw/<match_id>/` | verified official files and `download_manifest.json`; immutable | no |
| `data/processed/defensive_twin.duckdb` | `matches`, `teams`, `players`, `tracking_players`, `tracking_ball`, `pose_source_frames`, `pose_skeletons`, `pose_metrics`, `dynamic_events`, `phases_of_play`, `source_files`, `processing_runs`; derived `event_window`, `player_kinematics_10hz`, `pose_features_25hz` with the `derived_tables` catalog | no |
| `data/processed/derived/` | optional Parquet export with lineage sidecars (`materialize_features.py --export-parquet`) | no |
| `data/cache/`, `logs/` | disposable | no |
| `experiments/<id>/` | immutable experiment records (spec 11) | yes |
| `artifacts/` | generated evidence: audits, inventory, reports, verification output (`artifacts/README.md`) | yes, small files only |

DuckDB is embedded, columnar and open source, with no server. It handles both
matches at full pose resolution. A Parquet lake can be reconsidered when a measured
performance need appears (spec 26).

## API boundary

- The API is read-only. All responses carry `schema_version`.
- Analytical payloads carry metric or model versions, lineage labels and explicit
  `unavailable` states with reasons.
- Errors use one stable model: `error {code, message, details}`.
- Requests are bounded by time window or by a single frame, and there is no raw-file
  download endpoint.
- The full contract is [spec 23](23_API_CONTRACT.md).

## Configuration and versioning

- One configuration file: `config/settings.json`. It holds the matches, the pinned
  source revision, the store path and versioned research parameters (spec 24).
  `config/visual_assets.json` maps optional presentation assets only.
- Versions are independent:
  - the store contract (`data contract v2`, `derived_v1`);
  - metric and model versions (`facing_v2`, `drs_v0_3`, `reach_xy_v1`, …);
  - experiment ids (`exp_YYYYMMDD_<slug>_vNN`);
  - UI contracts (`episode_v1`, `insights_v1`).
- Python dependencies are pinned in `requirements.txt` (runtime) and
  `requirements-dev.txt` (Playwright, ruff).
## Match page

One page holds the cover, the full match and the findings
([ADR-0011](adr/0011-one-match-page-with-layers.md), [ADR-0010](adr/0010-immersive-match-view.md)).
It has its own disposable renderer and uses the shared playback controller and pose
buffer. The pitch, optional headset and 2D map share one selection and playhead.
The layers come from `app/threat.py`, `app/body_load.py` and `app/live_match.py`, served by
`app/live_api.py` ([spec 34](34_MATCH_LAYERS.md)). Whole-match documents are cached per store
version; pitch control is requested in short windows ahead of the playhead.

## Match dashboard
[ADR-0012](adr/0012-match-analysis.md) places analysis on the arena clock and adds an on-demand read of running postures.

[ADR-0014](adr/0014-private-match-packages.md) adds a [standalone build](35_STATIC_PORTAL.md).
The static entry point reads local indexed documents through the same browser API
adapter. No database or application server is deployed to Pages.
