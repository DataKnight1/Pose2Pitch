# Architecture Audit (P0-01)

- Date: 2026-10-10
- Revision audited: `de950bc3772b4fd5539d18d28baf2bf7b377dfe4` (single commit, "Initial public release")
- Scope: every Python module, script, test, frontend module and spec file in the tree
  (176 files). Behaviour claims were checked by running code; see
  [`BASELINE_REPORT.md`](../development/BASELINE_REPORT.md).

## 1. Dependency map

```text
SkillCorner/opendata (GitHub raw + LFS media)      SkillCorner/opendata-bodypose (HF)
        |                                                   |
        v                                                   v
scripts/download_data.py ------------------------> data/raw/<match_id>/   (immutable, gitignored)
        |
        v
scripts/process_data.py  (imports app.metrics.pose_features, app.maintenance)
        |  tracking: DuckDB read_ndjson bulk insert
        |  pose:     zip stream -> TSV -> COPY (pose_source_frames, pose_skeletons, pose_metrics)
        |  events/phases: csv.DictReader -> generic columns + raw_json
        v
data/processed/defensive_twin.duckdb
        |            \
        |             scripts/validate_data.py, audit_pose_retention.py, backfill_pose_lineage.py
        v
app/db.py  <- app/config.py (config/settings.json)
        |
app/services.py  (SQL + app.metrics + app.performance + app.pose_playback)
app/readers.py   (allow-listed raw-file streaming for native readers)
        |
app/server.py (FastAPI, static mount of web/)
        |
web/index.html + web/js/*.js (vanilla ES modules, vendored Three.js/Lucide; no Node)
```

## 2. Component register

| Component | Files | Responsibility | Inputs | Outputs | Known limitations (verified) |
|---|---|---|---|---|---|
| Configuration | `app/config.py`, `config/settings.json` | match allow-list, DB path, research constants | JSON | dict | upstream branch is the moving `master`; research thresholds partly hard-coded elsewhere |
| Acquisition | `scripts/download_data.py` | resumable HTTP download of 5 files/match | GitHub raw/media, HF | `data/raw/<id>/*`, `download_manifest.json` | no checksum verification of tracking or pose; ignores upstream `MANIFEST.json`; no pinned revision (D7) |
| Ingestion | `scripts/process_data.py` | normalize to DuckDB, transactional per match | raw files | 11 tables | `timestamp_ms` not unique across periods (D1); events lose `period`, `event_id`, `frame_end` (D3); null-period rows get `frame*100` |
| Pose retention v2 | `process_data.ingest_pose`, `scripts/audit_pose_retention.py`, `scripts/pose_validation.py` | byte-exact source text, every player entry, ordinal lineage | pose zip | `pose_source_frames`, `pose_skeletons`, `pose_metrics` | well tested; cannot be exercised on full archives in this environment |
| Pose geometry | `app/metrics.py` | angles, axes, facing, stance, DRS | joint dicts | floats/dicts | ball-proximity facing resolver is circular; unresolved facing returns a number (D4); DRS includes confidence and silently renormalizes (D5) |
| Physical review | `app/performance.py`, `services.performance_review` | distance/speed/accel percentiles, demo flags | tracking | JSON | explicit EXPERIMENTAL label; raw frame-difference speeds without smoothing (upstream recommends smoothing) |
| Playback reads | `app/pose_playback.py`, `services.tracking_segment` | bounded tracking + pose windows | DB | JSON | segment merges periods in overlap window (D1) |
| Player snapshot | `services.player_snapshot` | context, facing, DRS at one time | DB | JSON | own goal fixed per team (D2); nearest timestamp chosen across periods (D1) |
| Event context | `services.event_context` | nearest events/phases | DB | JSON | not period-aware (D1); returns raw JSON blobs |
| API | `app/server.py`, `app/readers.py` | FastAPI routes, static files | services | HTTP | errors are plain `detail` strings, not the documented error model; no `schema_version` on most responses |
| Frontend | `web/js/app.js`, `playback.js`, `pose-buffer.js`, `pitch.js`, `match3d.js`, `measured-body.js`, `pose*.js`, `charts.js` | match workspace, 3D pitch, team bodies, panels | API | DOM/Canvas/WebGL | scalar timeline cannot represent two periods with overlapping clocks (D1) |
| Native readers | `web/readers/*` (vendored MIT) | upstream Tracking Viewer / Events Explorer | allow-listed raw files | iframe | intentionally independent clock |
| Asset preparation | `scripts/prepare_assets.py`, `app/visual_assets.py` | optional local photos/logos | local folders | `web/assets/...` | UI-only; excluded from analytics as required |
| Browser verification | `scripts/verify_*.py`, `tests/test_*browser*`, `test_match3d.py`, `test_pose_*` | Playwright checks, screenshots | running server / static files | reports | require Playwright build matching installed Chromium |

## 3. Functionality that must be preserved

1. Full-resolution pose retention v2 (`30_TEAM_POSE_PLAYBACK.md`): exact source text,
   every player entry, `source_observation` lineage, archive audit.
2. Team-wide articulated bodies with the documented display-only alignment
   (≤240 ms blend between measured samples, ≤120 ms nearest, otherwise missing).
3. Native SkillCorner readers with the four-file allow-list and path containment.
4. Bounded API windows (≤120 s segments; 15 s browser windows; 6-window cache).
5. Missing-pose honesty (`NO POSE` markers, no POV without resolved facing).
6. Separation of optional visual assets from analytics.
7. Transactional processing with rollback and success records.

## 4. Specification vs implementation gaps

| Spec | Requirement | Implementation state |
|---|---|---|
| 05 Architecture | Parquet feature store, `src/defensive_twin` package, React UI | Not adopted: DuckDB-only store, flat `app/`, vanilla JS. The vanilla-JS choice is *required* by AGENTS.md rule 9 (no Node/npm); the spec text is outdated. |
| 06 Data contracts | `player_frame_25hz`, `pose_features_25hz`, `defensive_features_25hz`, `event_window` | Not materialized; features computed on request. |
| 06 Data contracts | key `(match_id, period, timestamp_ms)` | Violated by queries (D1). |
| 07 Pipeline | inventory manifest, schema validation, data-quality report per match | Only row-count validation exists. |
| 08 Pose analytics | conservative facing resolver, named hip-angle fields | Resolver circular (D4); `left_hip_deg` is shoulder–hip–knee without a definition ID. |
| 09 Defensive metrics | confidence separate, no silent reweighting, tracking-only benchmark | Violated (D5); no benchmark exists. |
| 10 Experimentation | EXP-001…009 | None run; `experiments/runs/` empty. |
| 11 Experiment store | registry, manifests | Not implemented. |
| 14 Testing | contract + integration tests, CI | No CI workflow; no source-schema contract tests. |
| 15 Reproducibility | lockfile, `.python-version` | Pinned `requirements.txt` only. |
| 23 API contract | envelope, error model, `/api/v1` | Partial: dashboard namespace only. |
| 25 Git workflow | CI checks, data-file scan | Absent. |

## 5. Outdated or conflicting documentation

- `docs/IMPLEMENTATION_STATUS.md` says "5 Hz compact skeleton store", superseded by
  retention v2 (25 Hz full).
- `docs/spec/AGENTS_SPEC.md` points to `docs/01_...` paths that live under `docs/spec/`.
- `docs/spec/05_ARCHITECTURE.md` (React, Parquet, `uv`, `pnpm`) conflicts with the
  operational constraint "no Node/npm" and with the shipped architecture. Resolution:
  ADR-0006 records the as-built architecture; the operational constraint wins.
- `docs/spec/15_REPRODUCIBILITY.md` lists a `pnpm` frontend lockfile; not applicable.
- README "DRS 0.1" while code returns `0.1-experimental` *and* `0.2-core/context`.

## 6. Technical debt (prioritized)

1. D1/D2/D4/D5 correctness defects (see source audit).
2. No source-contract validation; ingestion picks columns by fuzzy `first_present`.
3. No experiment harness or registry; DRS weights are unvalidated constants.
4. API error model and versioning inconsistent with spec 23.
5. No CI; test suite silently skips 12 browser tests without Playwright.
6. Kinematics use unsmoothed 100 ms finite differences.
