# File inventory — 2026-10-10 (before consolidation)

Snapshot of every tracked file at commit `549a634`, the merge of the UX and research
branches that the consolidation starts from. The process and outcome are described in
[REPOSITORY_CONSOLIDATION.md](REPOSITORY_CONSOLIDATION.md). This is a dated record: paths
are as they were *before* the cleanup.

- **Class:**
  - `ACTIVE_REQUIRED`: needed to run, test or reproduce, or immutable evidence.
  - `ACTIVE_SUPPORTING`: current documentation or tooling that is not on the critical path.
  - `GENERATED`: produced by a script and kept as evidence.
  - `SUPERSEDED_HISTORICAL`: replaced by a newer artefact; kept or archived only where provenance matters.
  - `DUPLICATE`: same content or role as another file.
  - `OBSOLETE`: nothing uses it and it describes nothing current.
  - `UNKNOWN_NEEDS_REVIEW`: needs a human decision.
- **In-refs:** the number of other tracked text files that name the file. A file counts
  as naming it when it contains the full path, contains the basename (only when the
  basename is unique and not generic), or has a Markdown link that resolves to it.
  Generators count, so a screenshot is "referenced" by the script that writes it.
  Vendored readers and libraries are not scanned.
- **Action:** what the consolidation does. Up to three referrers are listed for every
  file that is moved, rewritten or deleted; all of them are updated.

| Class | Files |
|---|---:|
| `ACTIVE_REQUIRED` | 247 |
| `ACTIVE_SUPPORTING` | 35 |
| `DUPLICATE` | 3 |
| `GENERATED` | 37 |
| `OBSOLETE` | 11 |
| `SUPERSEDED_HISTORICAL` | 37 |
| `UNKNOWN_NEEDS_REVIEW` | 1 |
| **total** | **371** |


### `.github`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `.github/workflows/ci.yml` | ACTIVE_REQUIRED | 3 | update | current; add the documentation check; refs: `README.md`, `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md` |
| `.github/workflows/full-data.yml` | ACTIVE_REQUIRED | 3 | update | current; audit report path; refs: `README.md`, `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md` |

### `(root)`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `.gitignore` | ACTIVE_REQUIRED | 6 | update | current; drop experiments/runs rule; refs: `PROJECT_FILE_MANIFEST.txt`, `delivery/TASK_REGISTER.md`, `docs/audit/BASELINE_REPORT.md` +3 |
| `AGENTS.md` | ACTIVE_REQUIRED | 18 | update | current; single mandatory agent contract; absorbs docs/spec/AGENTS_SPEC.md (photo/logo rule reconciled); refs: `CONTRIBUTING.md`, `PROJECT_FILE_MANIFEST.txt`, `README.md` +15 |
| `CODE_OF_CONDUCT.md` | ACTIVE_SUPPORTING | 2 | keep | community file |
| `CONTRIBUTING.md` | ACTIVE_SUPPORTING | 2 | keep (point at AGENTS.md hierarchy) | community file; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/spec/12_NAMING_AND_REPO_CONVENTIONS.md` |
| `LICENSE.md` | ACTIVE_REQUIRED | 6 | keep | build, launcher, configuration or data-directory placeholder |
| `PROJECT_FILE_MANIFEST.txt` | OBSOLETE | 0 | delete | absolute export paths and __pycache__ entries from the initial export; 108 of 371 files, none current; `git ls-files` is authoritative |
| `README.md` | ACTIVE_REQUIRED | 16 | update | current; navigation to docs/README.md; new paths; refs: `.gitignore`, `PROJECT_FILE_MANIFEST.txt`, `app/analytics_api.py` +13 |
| `RUN_DEFENSIVE_TWIN.bat` | ACTIVE_REQUIRED | 7 | keep | build, launcher, configuration or data-directory placeholder |

### `app`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `app/__init__.py` | ACTIVE_REQUIRED | 1 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/ablation.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/analytics_api.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/anchors.py` | ACTIVE_REQUIRED | 5 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/choice_eval.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/config.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/contracts.py` | ACTIVE_REQUIRED | 3 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/db.py` | ACTIVE_REQUIRED | 2 | remove dead code | runtime module; unreferenced definitions: table_exists(); refs: `PROJECT_FILE_MANIFEST.txt`, `docs/audit/ARCHITECTURE_AUDIT.md` |
| `app/decisions.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/derived_store.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/episodes.py` | ACTIVE_REQUIRED | 5 | use app/experiment.py::load_evidence_run | runtime module; one of four copies of the 'which experiment run counts as evidence' rule; refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md`, `docs/spec/22_UI_DATA_LINEAGE.md` +2 |
| `app/evaluation.py` | ACTIVE_REQUIRED | 2 | remove dead code | runtime module; unreferenced definitions: blocks_of(); refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md` |
| `app/event_windows.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/experiment.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/frame_state.py` | ACTIVE_REQUIRED | 3 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/insights.py` | ACTIVE_REQUIRED | 3 | use app/experiment.py::load_evidence_run | runtime module; one of four copies of the 'which experiment run counts as evidence' rule; refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md`, `docs/spec/23_API_CONTRACT.md` |
| `app/interception.py` | ACTIVE_REQUIRED | 3 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/kinematics.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/maintenance.py` | ACTIVE_REQUIRED | 0 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/metrics.py` | ACTIVE_REQUIRED | 5 | remove dead code | runtime module; unreferenced definitions: distance3(), circular_difference_deg(), compact_skeleton(), NearestContext; refs: `PROJECT_FILE_MANIFEST.txt`, `README.md`, `delivery/TASK_REGISTER.md` +2 |
| `app/opportunities.py` | ACTIVE_REQUIRED | 3 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/orientation.py` | ACTIVE_REQUIRED | 7 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/performance.py` | ACTIVE_REQUIRED | 1 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/pitch_geometry.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/pose_features.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/pose_playback.py` | ACTIVE_REQUIRED | 2 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/pose_quality.py` | ACTIVE_REQUIRED | 3 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/reachability.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/readers.py` | ACTIVE_REQUIRED | 1 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/reports.py` | ACTIVE_REQUIRED | 5 | use app/experiment.py::load_evidence_run | runtime module; one of four copies of the 'which experiment run counts as evidence' rule; refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md`, `docs/spec/27_ANALYTICAL_REPORTING.md` +2 |
| `app/server.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/services.py` | ACTIVE_REQUIRED | 5 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/sync.py` | ACTIVE_REQUIRED | 6 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/tactical_metrics.py` | ACTIVE_REQUIRED | 3 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/visual_access.py` | ACTIVE_REQUIRED | 4 | keep | runtime/analytics module imported by the server, scripts or tests |
| `app/visual_assets.py` | ACTIVE_REQUIRED | 1 | keep | runtime/analytics module imported by the server, scripts or tests |

### `articles`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `articles/2026-09-21_physical_demand_model.md` | ACTIVE_SUPPORTING | 1 | move → docs/research/articles/2026-09-21_physical_demand_model.md | active document filed by audience; refs: `articles/README.md` |
| `articles/2026-09-21_skillcorner_viz_tools.md` | ACTIVE_SUPPORTING | 1 | move → docs/research/articles/2026-09-21_skillcorner_viz_tools.md | active document filed by audience; refs: `articles/README.md` |
| `articles/README.md` | ACTIVE_SUPPORTING | 0 | move → docs/research/articles/README.md | active document filed by audience |

### `artifacts`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `artifacts/audit/pose_retention_full_audit.json` | GENERATED | 4 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/audit/pose_retention_sample_audit.json` | GENERATED | 2 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/audit/source_audit.json` | GENERATED | 3 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/manifests/data_inventory.json` | GENERATED | 7 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/pose-retention-audit.json` | DUPLICATE | 2 | delete | same counts and hashes as artifacts/audit/pose_retention_full_audit.json (P1-03 evidence) except the Windows database path; script default moves under artifacts/audit/; refs: `.github/workflows/full-data.yml`, `scripts/audit_pose_retention.py` |
| `artifacts/reports/1925299/post_match_report.json` | GENERATED | 0 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/reports/1925299/post_match_report.md` | GENERATED | 1 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/reports/1996435/post_match_report.json` | GENERATED | 0 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/reports/1996435/post_match_report.md` | GENERATED | 1 | keep | audit/report/manifest output cited as task evidence |
| `artifacts/ui/analysis-options.png` | GENERATED | 0 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/analysis-reach.png` | GENERATED | 1 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/analysis-report.json` | GENERATED | 3 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/analysis-space.png` | GENERATED | 0 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/analysis-vision.png` | GENERATED | 0 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/assets-second-match.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/current-desktop.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/dashboard-1440.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/dashboard-375.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/dashboard-768.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/mobile-debug.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/period-clock-2h.png` | GENERATED | 1 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/period-clock-report.json` | GENERATED | 4 | keep | verify-script output cited as task evidence (P1-04 / P5-03) |
| `artifacts/ui/pose-1440.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/pose-375.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/pose-768.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/readers-1925299.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/readers-1996435.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/readers-events.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/readers-mobile.png` | SUPERSEDED_HISTORICAL | 1 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json; refs: `scripts/verify_readers.py` |
| `artifacts/ui/readers-report.json` | SUPERSEDED_HISTORICAL | 1 | delete | initial-release verify report; same checks re-run against the Lab in ux_v2/legacy-checks.json; refs: `scripts/verify_readers.py` |
| `artifacts/ui/readers-tracking.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/readiness-labels.png` | GENERATED | 2 | keep | screenshot cited as evidence (UX audit 'before' state / P8-01 labels) |
| `artifacts/ui/report.json` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify report; same checks re-run against the Lab in ux_v2/legacy-checks.json |
| `artifacts/ui/team-pose-1440.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/team-pose-375.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/team-pose-report.json` | SUPERSEDED_HISTORICAL | 1 | delete | initial-release verify report; same checks re-run against the Lab in ux_v2/legacy-checks.json; refs: `scripts/verify_team_pose.py` |
| `artifacts/ui/team-poses-desktop.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/team-poses-final-mobile.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/team-poses-final.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/team-poses-follow.png` | OBSOLETE | 0 | delete | debug/one-off screenshot; produced by no current script and referenced nowhere |
| `artifacts/ui/tracking-mobile.png` | SUPERSEDED_HISTORICAL | 1 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json; refs: `scripts/verify_readers.py` |
| `artifacts/ui/ux_v2/insights-1440.png` | GENERATED | 2 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/insights-375.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/insights-768.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/lab-models-1440.png` | GENERATED | 3 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/lab-replay-from-studio-1440.png` | GENERATED | 3 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/legacy-checks.json` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/report.json` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-compare-1440.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-compare-375.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-compare-768.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-evidence-1440.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-explain-1440.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-observe-1440.png` | GENERATED | 2 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-pose-inspector-1440.png` | GENERATED | 3 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-understand-1440.png` | GENERATED | 1 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/ux_v2/studio-xy-only-compare-1440.png` | GENERATED | 3 | keep | verify_ux.py / legacy re-check output; P5-04 evidence set |
| `artifacts/ui/workspace-match-1024.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-match-1440.png` | GENERATED | 1 | keep | screenshot cited as evidence (UX audit 'before' state / P8-01 labels) |
| `artifacts/ui/workspace-match-1920.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-match-375.png` | GENERATED | 0 | keep | screenshot cited as evidence (UX audit 'before' state / P8-01 labels) |
| `artifacts/ui/workspace-match-768.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-metrics-1024.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-metrics-1440.png` | GENERATED | 1 | keep | screenshot cited as evidence (UX audit 'before' state / P8-01 labels) |
| `artifacts/ui/workspace-metrics-1920.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-metrics-375.png` | GENERATED | 0 | keep | screenshot cited as evidence (UX audit 'before' state / P8-01 labels) |
| `artifacts/ui/workspace-metrics-768.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-pose-1024.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-pose-1440.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-pose-1920.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-pose-375.png` | GENERATED | 0 | keep | screenshot cited as evidence (UX audit 'before' state / P8-01 labels) |
| `artifacts/ui/workspace-pose-768.png` | SUPERSEDED_HISTORICAL | 0 | delete | initial-release verify output of the pre-ux_v2 layout; regenerable; superseded by ux_v2/legacy-checks.json |
| `artifacts/ui/workspace-report.json` | SUPERSEDED_HISTORICAL | 1 | delete | initial-release verify report; same checks re-run against the Lab in ux_v2/legacy-checks.json; refs: `scripts/verify_workspace.py` |

### `config`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `config/settings.json` | ACTIVE_REQUIRED | 13 | keep | build, launcher, configuration or data-directory placeholder |
| `config/visual_assets.json` | ACTIVE_REQUIRED | 4 | keep | build, launcher, configuration or data-directory placeholder |

### `data`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `data/README.md` | ACTIVE_REQUIRED | 1 | keep | build, launcher, configuration or data-directory placeholder |
| `data/cache/.gitkeep` | ACTIVE_REQUIRED | 2 | keep | build, launcher, configuration or data-directory placeholder |
| `data/processed/.gitkeep` | ACTIVE_REQUIRED | 2 | keep | build, launcher, configuration or data-directory placeholder |
| `data/raw/.gitkeep` | ACTIVE_REQUIRED | 3 | keep | build, launcher, configuration or data-directory placeholder |

### `delivery`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `delivery/TASK_REGISTER.md` | ACTIVE_REQUIRED | 2 | move → delivery/README.md (+ rewrite) | register guide and reconciliation; P0-04 evidence; refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md` |
| `delivery/tasks.json` | ACTIVE_REQUIRED | 5 | update | current; evidence paths of moved files; stale notes; refs: `delivery/TASK_REGISTER.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/audit/EXECUTION_RECORD.md` +2 |

### `docs`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `docs/DATA_SOURCES.md` | ACTIVE_SUPPORTING | 1 | move → docs/data/DATA_SOURCES.md | active document filed by audience; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/IMPLEMENTATION_STATUS.md` | ACTIVE_SUPPORTING | 4 | update | current; remove statements contradicted by the full-archive evidence; refs: `PROJECT_FILE_MANIFEST.txt`, `README.md`, `docs/audit/ARCHITECTURE_AUDIT.md` +1 |
| `docs/QUICKSTART.md` | ACTIVE_SUPPORTING | 1 | move → docs/development/QUICKSTART.md | active document filed by audience; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/UI_REPAIR_NOTES.md` | SUPERSEDED_HISTORICAL | 1 | move → docs/archive/UI_REPAIR_NOTES.md | notes on one past UI repair; checks now in spec 14 and the verify scripts; refs: `docs/spec/04_DASHBOARD_VISUAL_SPEC.md` |
| `docs/audit/ARCHITECTURE_AUDIT.md` | SUPERSEDED_HISTORICAL | 3 | move → docs/architecture/ARCHITECTURE_AUDIT.md | P0-01 evidence; snapshot of de950bc; refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md`, `docs/spec/adr/0007-versioned-derived-tables.md` |
| `docs/audit/BASELINE_REPORT.md` | SUPERSEDED_HISTORICAL | 4 | move → docs/development/BASELINE_REPORT.md | P0-02 evidence; snapshot of de950bc; refs: `delivery/tasks.json`, `docs/audit/ARCHITECTURE_AUDIT.md`, `docs/audit/EXECUTION_RECORD.md` +1 |
| `docs/audit/EXECUTION_RECORD.md` | ACTIVE_REQUIRED | 7 | move → delivery/EXECUTION_RECORD.md | progress and evidence log (authoritative hierarchy); refs: `delivery/TASK_REGISTER.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/audit/BASELINE_REPORT.md` +4 |
| `docs/audit/RELEASE_READINESS.md` | ACTIVE_SUPPORTING | 3 | move → docs/release/RELEASE_READINESS.md | active document filed by audience; refs: `delivery/tasks.json`, `docs/audit/EXECUTION_RECORD.md`, `tools/release_check.py` |
| `docs/audit/SKILLCORNER_DATA_AUDIT.md` | ACTIVE_SUPPORTING | 13 | move → docs/data/SKILLCORNER_DATA_AUDIT.md | active document filed by audience; refs: `README.md`, `app/contracts.py`, `app/pitch_geometry.py` +10 |
| `docs/reference-dashboard.png` | SUPERSEDED_HISTORICAL | 1 | delete | unreferenced 1.8 MB concept render (initial release) superseded by spec 32; shows invented values for named real players; recoverable from de950bc; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/spec/00_PROJECT_CHARTER.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/01_COMPETITION_RULES.md` | ACTIVE_REQUIRED | 2 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/02_SOURCE_REGISTRY.md` | ACTIVE_REQUIRED | 5 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/03_PRODUCT_REQUIREMENTS.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/04_DASHBOARD_VISUAL_SPEC.md` | ACTIVE_REQUIRED | 3 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/05_ARCHITECTURE.md` | ACTIVE_SUPPORTING | 4 | update | current; rewrite as built (FastAPI, DuckDB, flat app/, vanilla ES modules); original design summarized in ADR-0006; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/audit/ARCHITECTURE_AUDIT.md`, `docs/spec/19_AI_AGENT_PLAYBOOK.md` +1 |
| `docs/spec/06_DATA_CONTRACTS.md` | ACTIVE_REQUIRED | 11 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/07_DATA_PIPELINE.md` | ACTIVE_SUPPORTING | 3 | update | current; replace uv/Parquet CLI targets with the real commands and storage; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/spec/19_AI_AGENT_PLAYBOOK.md`, `scripts/download_data.py` |
| `docs/spec/08_POSE_ANALYTICS.md` | ACTIVE_REQUIRED | 4 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/09_DEFENSIVE_METRICS.md` | ACTIVE_REQUIRED | 5 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/10_EXPERIMENTATION.md` | ACTIVE_REQUIRED | 2 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/11_EXPERIMENT_STORE.md` | ACTIVE_SUPPORTING | 5 | update | current; describe the real immutable experiments/<id>/ records (JSON, smoke/, posthoc/, arms); refs: `PROJECT_FILE_MANIFEST.txt`, `app/experiment.py`, `docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md` +2 |
| `docs/spec/12_NAMING_AND_REPO_CONVENTIONS.md` | ACTIVE_SUPPORTING | 1 | update | current; as-built tree; JavaScript instead of TypeScript; no configs/*.yaml; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/spec/13_ENGINEERING_STANDARDS.md` | ACTIVE_SUPPORTING | 1 | update | current; as-built tooling (ruff, pinned requirements, vanilla JS); drop mypy/Pydantic/React rules; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/spec/14_TESTING_AND_VALIDATION.md` | ACTIVE_SUPPORTING | 1 | update | current; release gate lists the commands that exist; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/spec/15_REPRODUCIBILITY.md` | ACTIVE_SUPPORTING | 3 | update | current; canonical clean-room sequence with pip/requirements, not uv/pnpm; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/audit/ARCHITECTURE_AUDIT.md`, `docs/spec/adr/0006-as-built-architecture.md` |
| `docs/spec/16_BUSINESS_APPROACH.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/17_ROADMAP.md` | SUPERSEDED_HISTORICAL | 2 | move → docs/archive/17_ROADMAP.md | historical September plan; reconciled against delivery/tasks.json; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/audit/EXECUTION_RECORD.md` |
| `docs/spec/18_RISK_REGISTER.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/19_AI_AGENT_PLAYBOOK.md` | DUPLICATE | 2 | delete | agent execution procedure; merged into docs/development/AGENT_WORKFLOW.md; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/audit/EXECUTION_RECORD.md` |
| `docs/spec/20_SUBMISSION_CHECKLIST.md` | ACTIVE_REQUIRED | 2 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/21_DEFINITIONS.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/22_UI_DATA_LINEAGE.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/23_API_CONTRACT.md` | ACTIVE_REQUIRED | 4 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/24_CONFIG_AND_SECRETS.md` | ACTIVE_SUPPORTING | 1 | update | current; config/settings.json is the single config file; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md` | ACTIVE_SUPPORTING | 1 | update | current; checks that exist in CI; branch policy for agents; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/spec/26_PERFORMANCE_BUDGET.md` | ACTIVE_SUPPORTING | 2 | update | current; remove Parquet/React targets; refs: `PROJECT_FILE_MANIFEST.txt`, `docs/spec/adr/0006-as-built-architecture.md` |
| `docs/spec/27_ANALYTICAL_REPORTING.md` | ACTIVE_REQUIRED | 5 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/28_DEMO_PERFORMANCE_RISK_MODEL.md` | ACTIVE_REQUIRED | 0 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/29_SKILLCORNER_READERS.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/30_TEAM_POSE_PLAYBACK.md` | ACTIVE_REQUIRED | 5 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md` | ACTIVE_REQUIRED | 5 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md` | ACTIVE_REQUIRED | 8 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/AGENTS_SPEC.md` | DUPLICATE | 3 | delete | second 'mandatory' agent contract; every rule is merged into AGENTS.md (photo/logo conflict reconciled); refs: `PROJECT_FILE_MANIFEST.txt`, `docs/audit/ARCHITECTURE_AUDIT.md`, `docs/audit/EXECUTION_RECORD.md` |
| `docs/spec/adr/0001-canonical-25hz-clock.md` | ACTIVE_REQUIRED | 3 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/adr/0002-facing-direction-disambiguation.md` | ACTIVE_REQUIRED | 3 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/adr/0003-drs-core-separation.md` | ACTIVE_REQUIRED | 1 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/adr/0004-period-aware-playback-clock.md` | ACTIVE_REQUIRED | 4 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/adr/0005-chirality-consensus-facing.md` | ACTIVE_REQUIRED | 3 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/adr/0006-as-built-architecture.md` | ACTIVE_SUPPORTING | 0 | update | current; add the superseded design for the record |
| `docs/spec/adr/0007-versioned-derived-tables.md` | ACTIVE_REQUIRED | 2 | keep | normative specification / ADR (stable path cited by code and API payloads) |
| `docs/spec/adr/README.md` | ACTIVE_SUPPORTING | 1 | update | current; index notes on realization; drop stale initial queue; refs: `PROJECT_FILE_MANIFEST.txt` |
| `docs/ux/HUMAN_EVALUATION.md` | ACTIVE_SUPPORTING | 3 | move → docs/product/HUMAN_EVALUATION.md | active document filed by audience; refs: `delivery/tasks.json`, `docs/IMPLEMENTATION_STATUS.md`, `docs/audit/EXECUTION_RECORD.md` |
| `docs/ux/UX_AUDIT.md` | ACTIVE_SUPPORTING | 5 | move → docs/product/UX_AUDIT.md | active document filed by audience; refs: `README.md`, `delivery/tasks.json`, `docs/IMPLEMENTATION_STATUS.md` +2 |

### `experiments`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `experiments/README.md` | ACTIVE_SUPPORTING | 1 | rewrite | experiment store guide; points at a non-existent runs/ layout; refs: `PROJECT_FILE_MANIFEST.txt` |
| `experiments/TEMPLATE.md` | ACTIVE_REQUIRED | 3 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/README.md` | ACTIVE_REQUIRED | 3 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/metrics.json` | ACTIVE_REQUIRED | 1 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/metrics.json` | ACTIVE_REQUIRED | 1 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/posthoc/offset_03.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/posthoc/offset_05.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/posthoc/offset_10.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/posthoc/offset_15.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/posthoc/offsets_summary.json` | ACTIVE_REQUIRED | 3 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/smoke/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/smoke/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/smoke/metrics.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/smoke/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/pose_arm/smoke/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pass_choice_xy_v01/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/README.md` | ACTIVE_REQUIRED | 2 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/metrics.json` | ACTIVE_REQUIRED | 1 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/smoke/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/smoke/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/smoke/metrics.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/smoke/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_coverage_v01/smoke/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/README.md` | ACTIVE_REQUIRED | 3 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/metrics.json` | ACTIVE_REQUIRED | 1 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/posthoc/tightness_like_for_like.json` | ACTIVE_REQUIRED | 3 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/smoke/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/smoke/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/smoke/metrics.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/smoke/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_pose_reachability_ablation_v01/smoke/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_reachability_xy_baseline_v01/README.md` | SUPERSEDED_HISTORICAL | 1 | keep (immutable) | superseded run (loader defect); kept as an immutable negative record |
| `experiments/exp_20261010_reachability_xy_baseline_v01/data_manifest.json` | SUPERSEDED_HISTORICAL | 0 | keep (immutable) | superseded run (loader defect); kept as an immutable negative record |
| `experiments/exp_20261010_reachability_xy_baseline_v01/environment.json` | SUPERSEDED_HISTORICAL | 0 | keep (immutable) | superseded run (loader defect); kept as an immutable negative record |
| `experiments/exp_20261010_reachability_xy_baseline_v01/metrics.json` | SUPERSEDED_HISTORICAL | 0 | keep (immutable) | superseded run (loader defect); kept as an immutable negative record |
| `experiments/exp_20261010_reachability_xy_baseline_v01/params.json` | SUPERSEDED_HISTORICAL | 0 | keep (immutable) | superseded run (loader defect); kept as an immutable negative record |
| `experiments/exp_20261010_reachability_xy_baseline_v01/run.json` | SUPERSEDED_HISTORICAL | 0 | keep (immutable) | superseded run (loader defect); kept as an immutable negative record |
| `experiments/exp_20261010_reachability_xy_baseline_v02/README.md` | ACTIVE_REQUIRED | 2 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_reachability_xy_baseline_v02/data_manifest.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_reachability_xy_baseline_v02/environment.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_reachability_xy_baseline_v02/metrics.json` | ACTIVE_REQUIRED | 1 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_reachability_xy_baseline_v02/params.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/exp_20261010_reachability_xy_baseline_v02/run.json` | ACTIVE_REQUIRED | 0 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/registry.md` | ACTIVE_REQUIRED | 2 | keep (immutable) | immutable experiment record (pre-registration, params, metrics, manifest) |
| `experiments/runs/.gitkeep` | OBSOLETE | 2 | delete | no code writes experiments/runs/; records live in experiments/<id>/; refs: `.gitignore`, `PROJECT_FILE_MANIFEST.txt` |

### `logs`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `logs/.gitkeep` | ACTIVE_REQUIRED | 1 | keep | build, launcher, configuration or data-directory placeholder |

### `(root)`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `requirements-dev.txt` | ACTIVE_REQUIRED | 3 | keep | build, launcher, configuration or data-directory placeholder |
| `requirements.txt` | ACTIVE_REQUIRED | 9 | keep | build, launcher, configuration or data-directory placeholder |
| `ruff.toml` | ACTIVE_REQUIRED | 2 | keep | build, launcher, configuration or data-directory placeholder |

### `scripts`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `scripts/audit_pose_retention.py` | ACTIVE_REQUIRED | 5 | update | current; default report path under artifacts/audit/; refs: `.github/workflows/full-data.yml`, `delivery/tasks.json`, `docs/audit/ARCHITECTURE_AUDIT.md` +2 |
| `scripts/audit_sources.py` | ACTIVE_SUPPORTING | 5 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/backfill_pose_lineage.py` | ACTIVE_SUPPORTING | 2 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/bootstrap.py` | ACTIVE_REQUIRED | 2 | keep | documented pipeline / experiment CLI |
| `scripts/build_reports.py` | ACTIVE_REQUIRED | 5 | keep | documented pipeline / experiment CLI |
| `scripts/common.py` | ACTIVE_REQUIRED | 2 | keep | documented pipeline / experiment CLI |
| `scripts/download_data.py` | ACTIVE_REQUIRED | 10 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/posthoc_pass_choice_offsets.py` | ACTIVE_REQUIRED | 1 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/posthoc_tightness_like_for_like.py` | ACTIVE_REQUIRED | 2 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/run_pass_choice_pose.py` | ACTIVE_REQUIRED | 5 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/run_pass_choice_xy.py` | ACTIVE_REQUIRED | 2 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/run_pose_coverage.py` | ACTIVE_REQUIRED | 5 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/run_pose_reachability_ablation.py` | ACTIVE_REQUIRED | 4 | keep | documented pipeline / experiment CLI |
| `scripts/experiments/run_reachability_xy_baseline.py` | ACTIVE_REQUIRED | 4 | keep | documented pipeline / experiment CLI |
| `scripts/materialize_features.py` | ACTIVE_REQUIRED | 8 | keep | documented pipeline / experiment CLI |
| `scripts/pose_validation.py` | ACTIVE_REQUIRED | 1 | keep | documented pipeline / experiment CLI |
| `scripts/prepare_assets.py` | ACTIVE_REQUIRED | 4 | keep | documented pipeline / experiment CLI |
| `scripts/process_data.py` | ACTIVE_REQUIRED | 14 | remove dead code | runtime module; unreferenced definitions: count_csv_rows(); refs: `.github/workflows/full-data.yml`, `PROJECT_FILE_MANIFEST.txt`, `README.md` +11 |
| `scripts/run_pose_evidence.py` | ACTIVE_SUPPORTING | 2 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/validate_data.py` | ACTIVE_REQUIRED | 12 | keep | documented pipeline / experiment CLI |
| `scripts/verify_analysis.py` | ACTIVE_SUPPORTING | 3 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/verify_period_clock.py` | ACTIVE_SUPPORTING | 3 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/verify_readers.py` | ACTIVE_SUPPORTING | 3 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/verify_team_pose.py` | ACTIVE_SUPPORTING | 3 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/verify_ui.py` | ACTIVE_SUPPORTING | 5 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/verify_ux.py` | ACTIVE_SUPPORTING | 6 | keep | documented CLI (live verification, audits, evidence chain) |
| `scripts/verify_workspace.py` | ACTIVE_SUPPORTING | 3 | keep | documented CLI (live verification, audits, evidence chain) |

### `tests`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `tests/fixtures/__init__.py` | ACTIVE_REQUIRED | 0 | keep | test suite / synthetic official-format fixture |
| `tests/fixtures/skillcorner_like.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_ablation.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_anchors.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_choice_eval.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_contracts.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_db_fetch.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_derived_store.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_design_tokens.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_download.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_episodes.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_evaluation.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_event_windows.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_experiment_record.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_integration_pipeline.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_interception.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_local_presentation.py` | ACTIVE_REQUIRED | 0 | keep | test suite / synthetic official-format fixture |
| `tests/test_match3d.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_metrics.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_opportunities.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_orientation.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_pitch_geometry.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_playback_browser.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_pose_buffer.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_pose_features.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_pose_ingestion.py` | ACTIVE_REQUIRED | 0 | keep | test suite / synthetic official-format fixture |
| `tests/test_pose_playback.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_pose_quality.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_pose_viewer.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_reachability.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_readers.py` | ACTIVE_REQUIRED | 0 | keep | test suite / synthetic official-format fixture |
| `tests/test_release_check.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_repo_hygiene.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_reports.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_static_contract.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_sync.py` | ACTIVE_REQUIRED | 3 | keep | test suite / synthetic official-format fixture |
| `tests/test_tactical_metrics.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_task_register.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |
| `tests/test_ux_browser.py` | ACTIVE_REQUIRED | 5 | keep | test suite / synthetic official-format fixture |
| `tests/test_validate_data.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_visual_access.py` | ACTIVE_REQUIRED | 1 | keep | test suite / synthetic official-format fixture |
| `tests/test_workspace.py` | ACTIVE_REQUIRED | 2 | keep | test suite / synthetic official-format fixture |

### `tools`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `tools/release_check.py` | ACTIVE_REQUIRED | 6 | keep | CI quality gate |
| `tools/repo_hygiene.py` | ACTIVE_REQUIRED | 5 | update | current; drop experiments/runs prefix; refs: `.github/workflows/ci.yml`, `README.md`, `delivery/tasks.json` +2 |
| `tools/task_register.py` | ACTIVE_REQUIRED | 7 | update | current; check evidence paths for every status; execution-record coverage; refs: `.github/workflows/ci.yml`, `README.md`, `delivery/TASK_REGISTER.md` +4 |

### `web`

| File | Class | In-refs | Action | Justification |
|---|---|---:|---|---|
| `web/assets/common/fallback-player.svg` | ACTIVE_REQUIRED | 3 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/common/fallback-team.svg` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/1802/README.md` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/1802/players/.gitkeep` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/1802/team.json` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/866/README.md` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/866/players/.gitkeep` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/866/team.json` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/869/README.md` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/869/players/.gitkeep` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/869/team.json` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/871/README.md` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/871/players/.gitkeep` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/assets/teams/871/team.json` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/css/app.css` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/css/readers.css` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/css/tokens.css` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/css/ux.css` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/index.html` | ACTIVE_REQUIRED | 7 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/analysis.js` | ACTIVE_REQUIRED | 4 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/api.js` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/app.js` | ACTIVE_REQUIRED | 8 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/charts.js` | ACTIVE_REQUIRED | 3 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/identity.js` | ACTIVE_REQUIRED | 4 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/insights.js` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/lab.js` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/main.js` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/match3d.js` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/measured-body.js` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/panels.js` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/pitch.js` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/playback.js` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/pose-buffer.js` | ACTIVE_REQUIRED | 6 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/pose.js` | ACTIVE_REQUIRED | 5 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/pose3d.js` | ACTIVE_REQUIRED | 3 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/readers.js` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/router.js` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/studio-chart.js` | ACTIVE_REQUIRED | 3 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/studio-pitch.js` | ACTIVE_REQUIRED | 3 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/studio.js` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/vendor/LICENSE.lucide` | ACTIVE_REQUIRED | 0 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/vendor/LICENSE.three` | ACTIVE_REQUIRED | 0 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/vendor/OrbitControls.js` | ACTIVE_REQUIRED | 2 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/vendor/README.md` | ACTIVE_REQUIRED | 0 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/vendor/lucide.min.js` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/vendor/three.module.min.js` | ACTIVE_REQUIRED | 3 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/js/workspace.js` | ACTIVE_REQUIRED | 6 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/readers/Dynamic_Events_Explorer.html` | UNKNOWN_NEEDS_REVIEW | 2 | keep; human review | 3 MB vendored reader page; provenance/licence review open in RELEASE_READINESS (human item); refs: `docs/audit/RELEASE_READINESS.md`, `web/js/readers.js` |
| `web/readers/LICENSE` | ACTIVE_REQUIRED | 0 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/readers/README.md` | ACTIVE_REQUIRED | 0 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
| `web/readers/SkillCorner_Tracking_Viewer.html` | ACTIVE_REQUIRED | 1 | keep | served frontend (static ES modules, CSS, vendored libraries, asset placeholders) |
