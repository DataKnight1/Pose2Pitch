# Execution Record

Per-task evidence in the format required by the execution protocol (§14). Statuses
mirror `delivery/tasks.json`. "Tested" means the listed commands were run and
passed; it never means scientifically validated.

---

### P0-01 — Full architecture audit
- **Status:** tested
- **Dependencies:** none
- **Files inspected:** all 176 tracked files (app/, scripts/, tests/, web/, docs/spec/, config/)
- **Files changed:** `docs/audit/ARCHITECTURE_AUDIT.md` (new)
- **Implementation summary:** dependency map, component register (responsibility, files, inputs, outputs, verified limitations), preserved-functionality list, spec-vs-implementation gaps, outdated docs.
- **Tests executed:** application import + route listing via `fastapi.testclient` (see BASELINE_REPORT §2).
- **Actual results:** 11 API routes enumerated; behaviour claims cross-checked against running code.
- **Data-quality findings:** see P0-03.
- **Scientific limitations:** n/a (engineering audit).
- **Evidence paths:** `docs/audit/ARCHITECTURE_AUDIT.md`
- **Next task:** P0-04

### P0-02 — Baseline execution
- **Status:** tested
- **Dependencies:** none
- **Files inspected:** `requirements.txt`, `tests/*`, `scripts/validate_data.py`, `app/server.py`
- **Files changed:** `docs/audit/BASELINE_REPORT.md` (new); `web/assets/teams/*/players/.gitkeep` (D6 fix)
- **Implementation summary:** clean venv from pinned requirements; full test run with and without browsers; API init; data validation.
- **Tests executed:** `pytest -q` (requirements only); `pytest -q` with `playwright==1.56.0`; `python scripts/validate_data.py`.
- **Actual results:** `1 failed, 34 passed, 12 skipped` → with Playwright `1 failed, 52 passed`; failure = missing `players/.gitkeep` (D6). After the fix and new register tests: `56 passed`. `validate_data.py` exits 1: no processed DB (expected; needs pose archives).
- **Data-quality findings:** none (no DB).
- **Scientific limitations:** n/a.
- **Evidence paths:** `docs/audit/BASELINE_REPORT.md`
- **Next task:** P0-03

### P0-03 — SkillCorner source audit
- **Status:** tested
- **Dependencies:** none
- **Files inspected:** upstream `README.md`, `data/bodypose/README.md`, `MANIFEST.json`, `src/data/pose_loading.py`, `src/features/pose_orientation.py`, tutorials 02/Part2, 02/Part4, 05/Part1; all raw files for 1925299 and 1996435; pose sample.
- **Files changed:** `docs/audit/SKILLCORNER_DATA_AUDIT.md` (new)
- **Implementation summary:** pinned upstream `4340d274572876239c154c90bc507a9b3250a656`; tracking verified against LFS oids; schemas, clocks, coordinate conventions and pose alignment measured from data.
- **Tests executed:** SHA-256 of tracking vs LFS pointer (both MATCH); DuckDB/Python measurements recorded in the audit.
- **Actual results:** defects D1–D7 and anomaly A1 confirmed (see audit §9); HF archives blocked.
- **Data-quality findings:** 3,231 / 1,011 cross-period timestamp collisions; event XY attack-normalized; pose-file XY ≠ tracking XY (median 0.36 m); phase 251 crosses period boundary.
- **Scientific limitations:** pose facts come from one 12.3 s phase (309 frames).
- **Evidence paths:** `docs/audit/SKILLCORNER_DATA_AUDIT.md`
- **Next task:** P1-04 / P1-05 (defect fixes)

### P0-04 — Implementation/specification reconciliation
- **Status:** tested
- **Dependencies:** P0-01, P0-03
- **Files inspected:** `docs/spec/17_ROADMAP.md`, `19_AI_AGENT_PLAYBOOK.md`, `AGENTS_SPEC.md`, filesystem search for the Delivery Kit
- **Files changed:** `delivery/tasks.json`, `delivery/TASK_REGISTER.md`, `tools/task_register.py`, `tests/test_task_register.py` (new)
- **Implementation summary:** kit absent → single reconciled backlog with dependency graph and evidence requirements; validator enforces consistency.
- **Tests executed:** `python tools/task_register.py check`; `pytest tests/test_task_register.py`.
- **Actual results:** `[OK] 32 tasks; register consistent`; tests pass.
- **Data-quality findings:** n/a.
- **Scientific limitations:** n/a.
- **Evidence paths:** `delivery/TASK_REGISTER.md`, `delivery/tasks.json`
- **Next task:** P1-04

### P1-04 — Period-aware temporal synchronization (defect D1)
- **Status:** tested
- **Dependencies:** P0-03
- **Files inspected:** `app/services.py`, `app/pose_playback.py`, `web/js/{app,playback,pose-buffer,api,workspace}.js`, upstream tutorials 02/Part4, 05/Part1
- **Files changed:** `app/sync.py` (new), `app/services.py`, `app/server.py`, `app/pose_playback.py`, `scripts/process_data.py`, `web/js/{api,app,playback,workspace}.js`, `docs/spec/adr/0004-period-aware-playback-clock.md`, specs 06/23
- **Implementation summary:** canonical `(period, timestamp_ms)` everywhere; derived 200 ms-aligned playback clock; period/timebase API parameters with explicit `period_resolution`; frames never merged across periods; null source time stays null; events/phases timed from tracking frames.
- **Tests executed:** `pytest -q` (123 passed); `scripts/verify_period_clock.py --url http://127.0.0.1:8765` against the real-data store.
- **Actual results:** `46:00` → frame 27610 (1st half) vs `2H 46:00` → frame 30850 (2nd half), 22 players each; all snapshot/timeline/context requests carry `period=`; 0 page errors.
- **Data-quality findings:** 3,231 / 1,011 overlapping timestamps resolved; 483 of the 3,231 overlap frames in 1925299 have empty `player_data` at source.
- **Scientific limitations:** none (deterministic transformation).
- **Evidence paths:** `tests/test_sync.py`, `tests/test_integration_pipeline.py`, `artifacts/ui/period-clock-report.json`
- **Next task:** P1-05

### P1-05 — Spatial coordinate normalization (defect D2)
- **Status:** tested
- **Files changed:** `app/pitch_geometry.py` (new), `app/services.py`
- **Implementation summary:** attacking direction per team and period from `home_team_side`; own/opponent goal; Dynamic Events un-mirroring (`right_to_left` rows are `(-x, -y)`); API exposes `own_goal_xy`, `attacking_side`, `x_start_pitch/y_start_pitch`.
- **Tests executed:** `tests/test_pitch_geometry.py`, integration test.
- **Actual results:** un-mirroring rule matches tracking at median 0.15–0.20 m on 2,051 real possession rows; 1925299 home own goal now +52.5 m in period 1 (was −52.5).
- **Evidence paths:** `docs/audit/SKILLCORNER_DATA_AUDIT.md` §3–4
- **Next task:** P1-02

### P1-02 — Reproducible verified source acquisition (defect D7)
- **Status:** tested
- **Files changed:** `scripts/download_data.py` (rewritten), `config/settings.json` (`github_revision` pinned), `scripts/process_data.py` (`source_files` lineage)
- **Implementation summary:** pinned upstream commit; tracking verified against LFS oid; pose archives against upstream `MANIFEST.json`; small files against git blob ids from a clone at the pinned revision; verified files reused; failed files quarantined (`.corrupt-<ts>`), never silently replaced; per-match manifests and `artifacts/manifests/data_inventory.json`.
- **Tests executed:** `tests/test_download.py` (7 passed); real run with `--pose-sample --upstream-clone`.
- **Actual results:** 8 match files + sample verified (`git_blob`, `lfs_oid`) and reused without re-download; both HF archives reported UNAVAILABLE (proxy 403).
- **Data-quality findings:** none.
- **Evidence paths:** `artifacts/manifests/data_inventory.json`
- **Next task:** facing/DRS fixes

### FIX-D4/D5 — facing_v2 resolver and DRS v0.3
- **Status:** tested (metric definitions changed; not scientifically validated)
- **Files changed:** `app/orientation.py` (new), `app/metrics.py`, `app/services.py`, `web/js/app.js`, `web/index.html`, `docs/spec/adr/0005-chirality-consensus-facing.md`, specs 08/09, `tests/test_orientation.py`, `tests/test_metrics.py`
- **Implementation summary:** chirality + label-free head consensus with uncertainty/width gates; no ball/velocity inputs; null facing unless ≥2 consistent signals; DRS confidence removed from score; missing components → null score plus named partial.
- **Tests executed:** `pytest tests/test_orientation.py tests/test_metrics.py` (39 passed).
- **Data-quality findings:** sample agreement 99.9 % (shoulder vs hip), 98.2 % (shoulder vs head).
- **Scientific limitations:** single 12.3 s phase; agreement within one estimator is not ground truth; thresholds provisional pending EXP-003.
- **Evidence paths:** `docs/audit/SKILLCORNER_DATA_AUDIT.md` §7

### Store rebuild defect (found during P1)
- `process_data.py --force` aborted DuckDB 1.3.2 with `InternalException: Attempted to dereference shared_ptr that is NULL!` when re-inserting a match while secondary ART indexes existed. The prior store survived (transaction rollback). Fix: drop secondary indexes at the start of every run (`drop_indexes`), recreate at the end. Regression covered by `tests/test_integration_pipeline.py`.

### P1-01 — Authoritative source contracts
- **Status:** tested
- **Files changed:** `app/contracts.py`, `tests/test_contracts.py`, `scripts/audit_sources.py`, `artifacts/audit/source_audit.json`
- **Implementation summary:** dependency-free validators with stable issue codes for match metadata, tracking, pose (29 joints, finite xyz, non-negative `p90_mae_cm`), Dynamic Events (required columns, types, possession-only context) and phases; reproducible audit script recomputing all audit facts.
- **Tests executed:** `pytest tests/test_contracts.py` (41 malformed/valid cases); `python scripts/audit_sources.py`.
- **Actual results:** 0 contract errors across both matches and the official pose sample (≈11 s).
- **Evidence paths:** `artifacts/audit/source_audit.json`

### P1-03 — Full-resolution pose preservation
- **Status:** tested (official sample; full archives blocked)
- **Tests executed:** `audit_pose_retention.audit_match` on the sample store.
- **Actual results:** 309 frames byte-exact; 9,888 player entries (4,935 null joints) and 4,953 metric rows reconciled.
- **Evidence paths:** `artifacts/audit/pose_retention_sample_audit.json`

### P1-06 — Skeleton signal quality
- **Status:** tested
- **Files changed:** `app/pose_quality.py`, `tests/test_pose_quality.py`
- **Summary:** validity, uncertainty gates, segment lengths, bilateral asymmetry, player-local deviation, hip-vs-player XY placement, facing discontinuities; filtered views never modify source.

### P1-07 — Missingness and uncertainty
- **Status:** blocked (harness verified)
- **Files changed:** `scripts/experiments/run_pose_coverage.py`
- **Actual results (smoke, not evidence):** coverage stratification and facing sensitivity run on the official sample; the loader defect below was found here (a stratum showed n = 0).

### P1-08 — Tactical event alignment
- **Status:** tested
- **Files changed:** `app/event_windows.py`, `app/anchors.py`, `tests/test_event_windows.py`, `tests/test_anchors.py`
- **Actual results:** 3,542 / 3,550 unique event windows (all four event families) on real data; 4 clipped at period boundaries. Phase joins switched to half-open intervals after 732 boundary-sharing phase pairs were found to duplicate anchor rows (443,891 → 439,871 rows, all keys unique).

### Defect: NULL read as 0 in experiment loaders
- DuckDB `fetchnumpy` returns masked arrays; `np.asarray` turns masked numbers into 0. Affected 3.7 % of anchors' previous-window velocity in `…xy_baseline_v01` (inflated `a_max`). Fixed with `app.db.fetch_arrays` + `tests/test_db_fetch.py`; v01 carries an erratum and is superseded by v02.

### P2-01/P2-02 — Episodes and XY baseline
- **Status:** P2-02 scientifically validated (internal, 2 matches)
- **Evidence paths:** `experiments/exp_20261010_reachability_xy_baseline_v02/`
- **Actual results:** E1–E3 met; see README.
- **Scientific limitations:** detected players only; two matches; calibration parameters are not physiology.

### P2-03/P2-04/P2-05/P2-06 — Pose features, pose-conditioned arrival, interception, metrics
- **Status:** tested (implementation); no empirical claim
- **Files changed:** `app/pose_features.py`, `app/reachability.py`, `app/interception.py`, `app/tactical_metrics.py`, `docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md`
- **Tests executed:** `tests/test_pose_features.py`, `tests/test_reachability.py` (scalar/vector equivalence), `tests/test_interception.py` (clear attack / clear defence / tie / unavailable), `tests/test_tactical_metrics.py`.

### P2-07 — Reachability evaluation and ablation
- **Status:** blocked
- **Evidence paths:** pre-registration `experiments/exp_20261010_pose_reachability_ablation_v01/README.md`; harness `app/ablation.py` validated on synthetic worlds (`tests/test_ablation.py`: detects real signal, rejects noise; the first analysis-B design failed and was replaced before pre-registration was committed); smoke run on the sample (`not_evidence`).

### P3-01..P3-05 — Orientation, visual access, opportunities, metrics, association
- **Status:** tested (implementation); P3-06 pose arm blocked
- **Files changed:** `app/visual_access.py`, `app/opportunities.py`, `app/decisions.py`, `app/evaluation.py` (conditional logit)
- **Notes:** Wide Open Gazes structure followed; constants not retrievable (arXiv blocked by egress policy) → explicit assumptions with sensitivity.

### P5 — API and UI integration
- **Status:** tested
- **Files changed:** `app/frame_state.py`, `app/analytics_api.py`, `web/js/analysis.js`, `web/index.html`, `web/css/app.css`, `scripts/verify_analysis.py`
- **Actual results:** all four Analysis layers render on real data with no page errors (`artifacts/ui/analysis-report.json`); `/space` optimized from 7.8 s to 0.29 s.

### P6 — CI and repository hygiene
- **Status:** tested locally (workflows not yet executed on GitHub: push blocked)
- **Files changed:** `.github/workflows/ci.yml`, `.github/workflows/full-data.yml`, `tools/repo_hygiene.py`, `ruff.toml`, `requirements-dev.txt`
- **Actual results:** `ruff check .` clean; hygiene gate clean; both workflows parse.

### P5-01 — Versioned analytical storage
- **Status:** tested
- **Files changed:** `app/derived_store.py`, `scripts/materialize_features.py`, `tests/test_derived_store.py`, `app/pose_features.py` (optional precomputed facing/quality), `scripts/process_data.py` (drop derived rows on rebuild), `scripts/validate_data.py`, `app/analytics_api.py` (`derived_tables` in provenance), ADR-0007, specs 06/07/23/26
- **Implementation summary:** three derived tables in the processed store with a lineage catalog (source hashes, parameters, versions, code commit, row count, UTC time); fingerprint-based idempotence; `VersionConflict` unless `--replace`; coexisting metric versions; transactional writes; Parquet export with lineage sidecars.
- **Tests executed:** `pytest tests/test_derived_store.py` (8 passed); real store: `python scripts/materialize_features.py --export-parquet`, then an idempotent re-run, then `python scripts/validate_data.py --allow-partial-pose`.
- **Actual results:** event_window 3,542 / 3,550 rows (equal to the P1-08 audit); player_kinematics_10hz 1,054,724 / 957,682 rows (1.3–1.5 s); pose_features_25hz 9,888 rows for the official sample (4,862 resolved, 40 ambiguous, 4,986 unavailable, incl. 4,935 null-joint entries); match 1996435 pose skipped (no input). The re-run reported every entry `up_to_date`; validation passed (PARTIAL store, 2 warnings); `/api/provenance` lists the catalog.
- **Scientific limitations:** none added; the tables are deterministic transforms. Facing remains EXPERIMENTAL.
- **Operational note:** an orphaned Python process from an earlier interrupted background task (the exit-144 `pkill` incident) had held a read lock on the store for 42 minutes; it was identified via `/proc/<pid>/fd` and stopped. The materializer now reports a locked store clearly instead of a traceback.

### P7-01 — Post-match analyst reports and case-study rules
- **Status:** in_progress (dependencies P2-07 / P3-06 blocked)
- **Files changed:** `app/reports.py`, `scripts/build_reports.py`, `tests/test_reports.py`, `app/analytics_api.py` (`/api/matches/{id}/report`), spec 27 (as built + case_rule_v1), spec 23
- **Implementation summary:** deterministic report JSON and Markdown following the spec 27 claim ladder. Values are labelled observed / estimated / model. Held-out results come only from completed, clean experiment runs. Case-study rule pre-declared, with its full eligibility funnel.
- **Tests executed:** `pytest tests/test_reports.py` (5 passed): exclusion order, observed/estimated/model separation, determinism, funnel completeness, forbidden-wording scan, unavailable sections, CLI and endpoint.
- **Actual results:** `artifacts/reports/1925299` has 936 engagement anchors and 0 eligible (848 without pose within ±20 ms because only the sample exists; 2 inside the sample fail the 10 cm p90 gate). `artifacts/reports/1996435`: case studies unavailable (no pose).
- **Scientific limitations:** no pose claim; the case-study rule's thresholds are design choices recorded before use.

### P8-01 — Competition and release readiness
- **Status:** in_progress (depends on P7-01; human items listed)
- **Files changed:** `docs/audit/RELEASE_READINESS.md`, `tools/release_check.py`, `tests/test_release_check.py`, `.github/workflows/ci.yml` (release check, full-history checkout), `web/index.html` / `web/js/app.js` (visible "synthetic reconstruction, not video" label; DRS note names the core variant and context status)
- **Tests executed:** `pytest tests/test_release_check.py` (3 passed); `python tools/release_check.py` (clean tree and history); a fresh clone with no data passed 263 tests, register, hygiene and ruff; Playwright check of the new labels (no page errors; `artifacts/ui/readiness-labels.png`; no horizontal scroll at 375 px).
- **Actual results:** see the readiness table. Open items: provenance and licence of a pre-existing 3 MB bundled reader page (kit colours verified as SkillCorner metadata), and the competition README (after the pose result). Blocked: the pose experiments. Human: region and eligibility, public repository, tags, pitch, dependency licence review.

### P5-04 — Insight-first experience (ux_v2)
- **Status:** human_review_required (software tested; task-based evaluation with unfamiliar analysts pending)
- **Branch:** `claude/fervent-pascal-uhbk1i`, based on `claude/keen-davinci-oxjxyb` (PR #1, unmerged at the time)
- **Files changed:** `docs/ux/UX_AUDIT.md`, `docs/ux/HUMAN_EVALUATION.md`, `docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md` (new); specs 04 (layout superseded), 22, 23, 26; `app/episodes.py`, `app/insights.py` (new); `app/reachability.py` (`pose_reach_boundaries`), `app/opportunities.py` (`passing_options_many`), `app/analytics_api.py`, `app/server.py`; `web/index.html`, `web/css/tokens.css`, `web/css/ux.css`, `web/js/{main,router,studio,studio-pitch,studio-chart,insights,lab}.js` (new), `web/js/{app,panels,api}.js` (Lab hooks); `scripts/verify_ux.py` (new), `scripts/common.py`, `scripts/verify_*.py` (Lab routes, period clock); tests below; CI browser job.
- **Implementation summary:** three destinations (Insights, Match Studio, Research Lab) with hash routes. Episodes are Dynamic Events engagements: SOURCE 10 Hz frames, pose joined within ±20 ms, XY reach vs pose-conditioned boundary, cover-point DRD series, holder options, observed next action, claim-labelled narrative, cached bundles. Insights are generated from experiment records, the store and case_rule_v1. The legacy workspace moved unchanged into Research Lab (lazy, deep-linkable).
- **Tests executed:** `pytest -q` (all); `tests/test_episodes.py` (pure functions, wording scan, API on fixture), `tests/test_ux_browser.py` (routing, display blending rules, steps, keyboard, reduced motion, late-response guard, errors, 1440/768/375), `tests/test_design_tokens.py` (WCAG contrast), batched-options equivalence; live: `scripts/verify_ux.py` and the legacy `verify_ui/workspace/team_pose/analysis/period_clock` against the Lab.
- **Actual results:** live UX path passed (60 fps playback, insight → episode 0.9 s); legacy checks passed except `verify_readers.py`'s final Events Explorer reload, which also fails on the unmodified dev branch against the same store (pre-existing; `artifacts/ui/ux_v2/legacy-checks.json`). Repaired pre-existing staleness in `verify_ui.py`/`verify_team_pose.py` (playback clock vs match time after ADR-0004; sample-only pose). Found and fixed during the work: overlapping Lab panels, transport below the fold, hidden-canvas negative radius, cache fingerprint read at call time.
- **Scientific limitations:** no new claim. The only pose episodes (9_757, 9_756) fail case_rule_v1 by < 1 cm and are labelled inspection only; reach_pose_v1 remains uncalibrated and the pose ablation blocked.

## Handoff — 2026-10-10

- **Git revision:** branch `claude/keen-davinci-oxjxyb`, pushed to `origin` on
  2026-10-10 once repository access was granted (earlier attempts returned HTTP 403).
  CI runs on pull requests and on `main`. No pull request has been opened yet, so the
  workflows have not run on GitHub.
- **Register:** `python tools/task_register.py board`.
  - Tested: P0-*, P1-01..06, P1-08, P2-01, P2-03..06, P3-02..05, P4-01, P5-01..03.
  - Scientifically validated (internal, 2 matches): P2-02.
  - Implementation complete: P3-01, P6-01 (workflows run on PRs and `main`; none opened yet).
  - In progress: P7-01, P8-01.
  - Blocked: P1-07, P2-07, P3-06.
- **Blockers (human action required):**
  1. `huggingface.co` is refused by the environment egress policy (CONNECT 403). Allow
     it, with its LFS/Xet download hosts, in the environment network settings, or place
     the two verified archives in `data/raw/<match_id>/`.
  2. ~~GitHub push refused~~: resolved on 2026-10-10 (branch pushed).
- **Next commands once the archives are present:**
  ```bash
  python scripts/download_data.py                                     # verifies the archives against the upstream manifest
  python scripts/process_data.py --force && python scripts/validate_data.py
  python scripts/materialize_features.py --replace
  python scripts/experiments/run_pose_coverage.py                     # P1-07
  python scripts/experiments/run_pose_reachability_ablation.py        # P2-07 (pre-registered)
  # P3-06: pose arm of exp_20261010_pass_choice_xy_v01 (pre-registered in its README)
  python scripts/build_reports.py                                     # P7-01 case studies under case_rule_v1
  ```
- **Unchanged rules for the next agent:** evidence runs refuse partial pose. Do not
  edit pre-registrations after results exist; version a new experiment instead. Report
  negative results as such.

## Session 2 — 2026-10-10 (after review by the repository owner)

### PR and CI
- Draft PR [DataKnight1/Pose2Pitch#1](https://github.com/DataKnight1/Pose2Pitch/pull/1) opened. First GitHub Actions run green on the first attempt:
  - `checks`: 247 passed, 13 skipped (browser tests without Playwright);
  - `browser`: 19 passed, covering every test skipped in `checks`.

### Pose archive access (P1-02 extension)
- **Still blocked.** `huggingface.co`, `hf.co`, `cdn-lfs*.hf.co` and `cas-bridge.xethub.hf.co` are all refused by the environment egress policy (CONNECT 403). The official manifest's `base_url` is on Hugging Face.
- Added `scripts/download_data.py --pose-from MATCH=PATH_OR_URL` for verified copies supplied by the owner (local path or signed bucket URL; `storage.googleapis.com` and `s3.amazonaws.com` are reachable). Bytes are accepted only if they match the pinned upstream manifest's SHA-256 and size. Mismatches are quarantined. Signed-URL query strings are never recorded. Tests: local copy, tampered copy, credential redaction.
- `scripts/run_pose_evidence.py`: one gated command for the whole evidence chain (download verify → full ingest → strict validation → retention audit → materialize → P1-07 → P2-07 → P3-06 → reports → release checks). It refuses a dirty worktree.

### P3-06 pose arm, prepared before data
- `app/choice_eval.py` (`choice_pose_v1`), `scripts/experiments/run_pass_choice_pose.py`, `tests/test_choice_eval.py`. The analysis plan is written into the pre-registered README (section 6) before any full pose existed. The criterion text is unchanged.
- Adversarial review: four lenses and 15 findings, each sent to a refutation-default verifier. 3 minor findings survived, all fixed before commit: measured-observation preference in the ±20 ms join, a deterministic tie-break on `source_observation`, and pass-outcome imbalance flags.
- Harness: detects a real synthetic visibility effect on both folds and manufactures none from noise. Smoke run on the official sample: 1 eligible decision, reported as `insufficient_eligible_decisions` (`not_evidence`).
- Ablation (P2-07): analysis A now also reports a reliability table and ECE per arm. This is a descriptive addition recorded in its README before the evidence run; S1–S3 are unchanged.

### Determinism fix (found while proving the XY experiment unchanged)
- Hashing the XY pass-choice design before and after the `app/decisions.py` change showed a raw difference. A canonical comparison (decisions by event, options by receiver) proved all features, labels and decision sets **bit-identical**. The raw difference was row order: the tracking query had no `ORDER BY`, so option order depended on DuckDB's scan order.
- Added `ORDER BY frame, player_id`. The canonical design is still identical. Recorded XY results are unaffected beyond floating-point summation order: the conditional logit and the tie-split top-1 do not depend on option order.

## Session 2 (continued): full-pose evidence, 2026-10-10

### Acquisition and store (P1-02, P1-03)
- Network access was widened by the owner. Both archives were downloaded and verified
  against the pinned upstream manifest:
  - 1925299: 623,408,231 B, SHA-256 `0415665098d5…`;
  - 1996435: 644,327,811 B, SHA-256 `64bcab2be977…`.
  The inventory was then re-verified with an upstream partial clone. Small files and
  the sample are now `git_blob`, tracking is `lfs_oid`, and pose is `upstream_manifest`.
- Full ingest took 25 min:
  - 1925299: 153,252 frames, 4,902,560 entries, 1,540,715 with joints;
  - 1996435: 144,052 frames, 4,320,150 entries, 1,571,830 with joints.
  Strict `validate_data.py` passed with pose status full for both matches.
- The retention audit passed for both matches
  (`artifacts/audit/pose_retention_full_audit.json`).
- Derived tables were materialized; `pose_features_25hz` took about 15 min per match.
- Note: `source_files` in the store still records `recorded_only` for small files from
  ingest time. The hashes are identical to the git-blob-verified files, and the
  inventory is authoritative.

### Experiments (all on clean commits)
- **P1-07 coverage** (`8047e90`): 98.3 % of detected player-frames have pose.
- **P2-07 ablation** (`08d9436`):
  - Attempt 1 aborted during loading with a DuckDB OOM (pose CTE). No metrics were
    produced. Fixed by grid-filtering the pose rows (identical rows) and logged in
    the README.
  - Results: S1 not met; S2 met (≈1 %).
  - S3 as run was confounded by mixed area estimators. A **post-hoc like-for-like
    check** (`posthoc_tightness_like_for_like.py`) shows S3 **not met**: the pose
    region is larger at 1.0 s on 1996435. The 1.5–2 s tightening is a post-hoc
    observation only.
- **P3-06 pose arm** (`08d9436`): pre-registered criterion met
  (Δ log-lik +0.43 [0.33, 0.51] / +0.44 [0.39, 0.49]).
  - **Exploratory decision-time analysis** (`b888578`, script committed before the
    run): gain +0.49 / +0.55 at 0.3 s, +0.06 / +0.06 at 1.5 s. It is mainly a late
    cue.
  - P3-06 is marked `human_review_required`: it validates predictive value, not
    awareness.
- **Reports** were regenerated with full pose. Case studies are eligible under
  case_rule_v1 (155 / 183). Fixed: a batch report build now records one git state.

### Verification of the write-ups
An adversarial workflow checked every number against the JSON outputs, each verdict
against the pre-registered rules, and the wording against spec 27 / AGENTS.md. Its
findings are recorded below once resolved.
- **Outcome of the write-up verification:** 30 findings across three lenses, each
  checked by a refutation-default verifier.
  - The substantive items were fixed in `8f56ebb`:
    - **S3 corrected to NOT MET:** the rule names no horizon, and under the
      like-for-like estimator the pose region is larger at 1.0 s on 1996435;
    - section 8 decision counts, after event ids were found to repeat across
      matches;
    - wording on top-1 CIs and on aiming vs search;
    - the coverage scope ("rarely", not "never");
    - several roundings.
  - Verdicts marked "refuted" were already fixed in the working tree when checked.
- The offsets post-hoc was rerun on clean commit `400660c`. The numbers were
  identical, the decision keys are now `(match_id, event_id)`, and git state is
  captured at start.
- Reports: the held-out results section now reads the pose evidence runs (ablation
  and pose arm) with claim levels and caveats, instead of a stale "blocked" line.
  P7-01 is `tested`; P8-01 is `human_review_required`.

## Merge of the insight-first UX branch — 2026-10-10

- **Merged:** `claude/fervent-pascal-uhbk1i` (P5-04, ux_v2) into `claude/keen-davinci-oxjxyb`
  (merge commit `8507bed`). No textual conflicts; 311 tests passed on the merged tree.
- **Reconciled after the merge:** the UX branch was written while the pose ablation was
  blocked, and hard-coded that status. Insights, the episode bundle (`model.pose_experiment`)
  and the Match Studio evidence table now read it from the committed experiment record
  (`app/reports.py::pose_experiment_status`). The status is `evidence_recorded` only for a
  completed, clean, non-smoke run, with the recorded S1–S3 verdict and per-match CIs read
  from `metrics.json`. The episode `quality.pose_source` now reports `full` for
  full-archive matches instead of always `sample`. Specs 23 and 32 are updated; tests:
  `tests/test_episodes.py` (both states, smoke runs ignored, narrative wording).
- **Open item, not verified here:** `insight_rule_v1` lists *every* pose-inspectable
  episode. With the full archives most engagements carry pose, so the Insights page may
  build one card per engagement. The full archives are not available in this
  environment, so this was not measured and the rule was not changed.

## Repository consolidation — 2026-10-10

### P6-02 — Repository consolidation
- **Status:** tested
- **Dependencies:** P6-01
- **Branch:** `claude/repo-cleanup`, from `claude/keen-davinci-oxjxyb` at `549a634` (merge of the UX branch). It is not merged into `main`.
- **Files inspected:** all 371 tracked files at `549a634` ([file inventory](../docs/development/FILE_INVENTORY_2026-10-10.md)).
- **Files changed:**
  - `AGENTS.md`: single contract; absorbs `docs/spec/AGENTS_SPEC.md`.
  - `docs/development/AGENT_WORKFLOW.md` (new): absorbs spec 19.
  - `delivery/README.md`: replaces `delivery/TASK_REGISTER.md`.
  - This record, moved from `docs/audit/`.
  - `docs/README.md` (new) and the section folders: `docs/audit/`, `docs/ux/`, the loose docs and `articles/` moved.
  - Spec 17 and the UI repair notes archived.
  - Specs 05, 07, 11, 12, 13, 14, 15, 24, 25 and 26 rewritten as built; ADR-0006 and the ADR index updated.
  - `artifacts/README.md` (new).
  - `tools/check_docs.py` (new) and `tools/task_register.py` (stronger checks).
  - `app/experiment.py::load_evidence_run`, used by `insights.py`, `reports.py` and `episodes.py`; dead code removed from `db.py`, `evaluation.py`, `metrics.py` and `process_data.py`.
  - `--help` handling added to three experiment runners and two tools.
  - 41 files deleted (obsolete, duplicate or superseded) and 8 new files added.
- **Implementation summary:** steps A–G of the consolidation brief. Full detail and migration notes are in [`docs/development/REPOSITORY_CONSOLIDATION.md`](../docs/development/REPOSITORY_CONSOLIDATION.md).
- **Tests executed:**
  - `python -m pytest -q` (Playwright installed): 325 passed;
  - the CI browser list: 30 passed;
  - a fresh venv with `requirements.txt` only (the CI `checks` job): 295 passed, 24 skipped;
  - a fresh clone without data: 325 passed;
  - `python -m ruff check .` (0.6.9): clean;
  - `tools/repo_hygiene.py`, `tools/release_check.py`, `tools/task_register.py check`, `tools/check_docs.py`: OK;
  - `scripts/validate_data.py --allow-partial-pose` on a store rebuilt here: OK (PARTIAL). Strict mode fails as designed, because the full pose archives cannot be downloaded in this environment;
  - API comparison of `549a634` and the cleanup head on the same store: 108 of 108 responses identical (static files, core and analytical API, reports, episodes, insights, provenance, readers, errors), with only the report's own code revision excluded;
  - live checks against the cleanup server: `verify_ux`, `verify_ui`, `verify_workspace`, `verify_analysis`, `verify_period_clock` and `verify_team_pose` passed. `verify_readers` is intermittent on both versions: on the final Events Explorer reload it passed 2 of 4 runs on the cleanup head and 1 of 4 on `549a634`. This is pre-existing (see P5-04).
- **Actual results:**
  - 371 → 338 tracked files; 19.7 → 11.6 MB of tracked content;
  - 0 broken local links, 0 stale path references;
  - every experiment record is byte-identical to `549a634`;
  - no task status changed. Two stale notes (P2-06, P3-05) now cite the recorded evidence.
- **Incident during validation:** `--help` on three experiment runners that did not parse arguments started real runs. Before being stopped, they rewrote three tracked experiment files in the working tree. The files were restored from Git before any commit. Fix: argument parsing plus `tests/test_cli_help.py`.
- **Data-quality findings:** n/a.
- **Scientific limitations:** none introduced. No metric, hypothesis, criterion or outcome changed.
- **Evidence paths:** `docs/development/REPOSITORY_CONSOLIDATION.md`, `docs/development/FILE_INVENTORY_2026-10-10.md`, `tools/check_docs.py`, `tests/test_check_docs.py`, `tests/test_cli_help.py`
- **Next task:** open items in the consolidation record (Insights curation with full pose, human reviews P3-06/P5-04/P8-01).

## Follow-up — 2026-10-10 (after the consolidation review)

### P5-05 — Insights curation bounded for full pose (insight_rule_v2)
- **Status:** tested (verification on the full archives pending)
- **Dependencies:** P5-04, P7-01
- **Files changed:** `app/insights.py` (`pose_episodes`, rule v2), `app/reports.py` (`representative_sample`, now shared with `select_case_studies`), `web/js/insights.js` (status-driven caption, rule label), `web/js/lab.js`, `app/analytics_api.py`; specs 22, 23, 32; tests in `tests/test_episodes.py` and `tests/test_ux_browser.py`.
- **Implementation summary:**
  - `insight_rule_v1` listed every pose-inspectable episode. With the full archives that is about 850 per match, so about 1,700 cards, roughly 100 s on the first `/api/insights`, and a startup warm-up that builds each card's full episode.
  - v2 shows the `case_rule_v1` representative case studies when a match has eligible engagements: the same seeded draw as the post-match report, through one shared function.
  - Otherwise v2 shows the earliest three inspection-only episodes. Nothing is ranked by outcome.
  - The caption that said "none meets the pre-declared case-study gate" is now worded from the cards' status. "Only processed pose window" appears only when no match has the full archive.
- **Tests executed:** `python -m pytest -q`: 328 passed. New tests:
  - Insights reproduces the reports' draw;
  - the inspection-only fallback is capped at three;
  - the browser caption is correct for both the sample store and a full-pose payload.
- **Actual results:** on the store rebuilt here (official pose sample), `build_insights` produces the same 12 cards with identical content before and after; only `rule` changes from v1 to v2.
- **Scientific limitations:** none introduced. The case rule, its seed and `n_representative` are unchanged. Not yet run against the full archives, which this environment cannot download.
- **Evidence paths:** `app/insights.py`, `tests/test_episodes.py`, `tests/test_ux_browser.py`

### Launcher: Python 3.11+ (P6-02 open item 3)
- **Files changed:** `RUN_DEFENSIVE_TWIN.bat`, `.gitattributes` (new), `tests/test_static_contract.py`.
- **Summary:** the launcher asked for "Python 3.10+", but the pinned NumPy 2.3 needs 3.11.
  It now checks the version of the Python it finds, and of the `.venv` Python after
  activation, and stops with a clear message below 3.11. Batch files are checked out
  with CRLF line endings, as `cmd.exe` expects.
- **Tests executed:** `tests/test_static_contract.py` asserts both version checks and the
  CRLF rule. The batch file itself was not run: this environment has no Windows.

### P6-03 — Code quality and PR policy
- **Status:** tested
- **Dependencies:** P6-02
- **Files changed:** `ruff.toml`; every Python module (docstrings, annotations, formatting);
  every `web/js` module (formatting, descriptions); `tools/js_style.py` (new);
  `tests/test_code_documentation.py` (new); `tests/test_match3d.py`; `.github/` (CI, full-data
  workflow, PR template, CODEOWNERS); `.git-blame-ignore-revs`; specs 05, 13 and 25;
  `docs/development/AGENT_WORKFLOW.md`; `README.md`.
- **Implementation summary:**
  - Python: `ruff format` at 120 columns, and ruff now enforces E501, pydocstyle (D, Google
    convention) and annotations (ANN, tests excepted). Every module, class and function,
    private and nested ones included, has a docstring; the test checks what ruff does not.
    Every function signature outside `tests/` is annotated. FastAPI JSON routes declare
    `response_model=None` so the annotations add no Pydantic validation.
  - JavaScript: `app.js`'s minified functions are expanded, code lines wrapped at 120
    columns, and all 274 undescribed functions, classes and methods described.
    `tools/js_style.py` checks both rules without Node tooling.
  - CI: `ruff format --check`, ruff installed from its single pin, superseded runs
    cancelled; the full-data workflow takes `pose_source` as a fixed choice passed
    through the environment, not interpolated into shell code.
  - Process: PR template, CODEOWNERS, and the PR and commit policy in spec 25: stacked
    PRs, green CI, merge commits only because experiment records cite commit hashes.
  - Fixes found on the way: the 3D pitch's screen-reader label called bodies blended
    between samples "measured" (AGENTS.md section 2.7); the Lab back link could point to
    an `undefined` episode; nested functions inside `with`/`if` blocks had escaped the
    docstring test.
- **Tests executed:** `python -m pytest -q` (333 passed, browser tests included),
  `ruff format --check .`, `ruff check .`, `python tools/js_style.py`,
  `python tools/check_docs.py`, `python tools/task_register.py check`,
  `python tools/repo_hygiene.py`; live `verify_ui`, `verify_workspace`, `verify_ux`,
  `verify_team_pose`, `verify_period_clock` and `verify_analysis` against a running server.
- **Actual results:**
  - API: 107 of 108 endpoint responses and the OpenAPI schema are identical before and after
    the annotations. The 108th, `/api/health`, differs only in the database path it reports,
    because the baseline copy used a symlinked store.
  - JavaScript reformat: every file has an identical token sequence, no newline was removed,
    and none was added at an automatic-semicolon-insertion restricted point.
  - Description pass: 313 comment lines added and no code line changed.
  - `verify_readers` fails on the Events Explorer reload, as it does on the untouched
    baseline (open item 2 of P6-02).
- **Data-quality findings:** none.
- **Scientific limitations:** none introduced. No metric, model, experiment record,
  pre-registration or outcome changed.
- **Not changed (reported):** the Lab's 2D pitch and Analysis canvas draw +y downwards while
  Match Studio and Insights draw it upwards (a product-wide convention to settle); commit
  subjects over 72 characters in already-pushed history (history is not rewritten).
- **Evidence paths:** `ruff.toml`, `tests/test_code_documentation.py`, `tools/js_style.py`,
  `.github/workflows/ci.yml`, `.github/pull_request_template.md`,
  `docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md`
- **Next task:** review and merge the stacked pull requests; apply the branch protection
  settings in spec 25.

## Follow-up — 2026-10-10 (after the merge to main)

### P8-01 — Competition README and reader provenance (status unchanged: human_review_required)
- **Files changed:** `README.md` (now the competition README); `docs/development/PROJECT_GUIDE.md` (the former
  README, links rewritten); `docs/README.md`; `docs/release/RELEASE_READINESS.md`; `docs/spec/25` and `29`;
  `docs/development/AGENT_WORKFLOW.md`; `.github/workflows/ci.yml`; `web/readers/README.md`; `tests/test_readers.py`.
- **Summary:**
  - The root `README.md` is the competition README: question, data, method, the pre-registered results with
    their verdicts, what they mean and do not mean, the product, reproduction, limitations and credits. It is
    893 words with 1 table and 1 figure. Every number is taken from an experiment write-up.
  - CI runs `release_check.py --competition-readme README.md`, so the limits stay enforced.
  - The bundled reader pages and their LICENSE are byte-identical (git blob ids) to `viz_tools/` and `LICENSE`
    in SkillCorner/opendata at the pinned revision `4340d27`, so they are SkillCorner's own tools under MIT.
    A test now keeps them identical.
- **Tests executed:** `python tools/release_check.py --competition-readme README.md` (OK: 893 words, 1 + 1);
  `python tools/check_docs.py`; `python -m pytest -q` (334 passed).
- **Still human:** the README wording and figure review, region, visibility, tags, the pitch and the licence
  review.

### P6-04 — Review follow-ups: UI fixes and the readers reload
- **Status:** tested
- **Dependencies:** P6-03
- **Files changed:** `web/js/readers.js`, `scripts/verify_readers.py`, `web/js/app.js`, `web/js/api.js`,
  `web/js/pitch.js`, `web/js/match3d.js`, `web/js/studio.js`, `web/js/playback.js`.
- **Implementation summary:**
  - `verify_readers` failed intermittently: 1 of 4 runs passed on the baseline. An instrumented reload showed two
    causes:
    - The events explorer renders its file input before its in-browser-compiled app binds the change handler.
      A cached reload dispatched `change` too early, so the file was ignored. `readers.js` now re-sends `change`
      until the file is read; the vendored page is unchanged.
    - Playwright's `select_option` re-fires `change` for an already selected match. The script now selects only a
      different match.
  - From the code review:
    - `chooseInitialPlayer` returns null instead of NaN;
    - `getJSON` keeps caller headers;
    - `transform()` sets `clipped` for non-finite points, so its existing guards work;
    - `speedColor` is now defined once;
    - an unused parameter was removed, the undeclared `state` fields are declared as `undefined`, and one block
      was re-indented.
- **Tests executed:** `python -m pytest -q` (334 passed, browser tests included); `verify_readers` 8 of 8
  consecutive passes; `verify_ui`, `verify_workspace`, `verify_ux` and `verify_team_pose` pass against a local
  server.
- **Not changed:**
  - The pitch y-axis convention: the Lab's 2D pitch and Analysis draw +y downwards, Match Studio and Insights
    upwards. This needs the owner's decision.
  - The hatch-pattern cache, because colours do not change at runtime.
  - The arrow in `analysis.js` that has no head.
- **Blocked:** P5-05's full-archive check, because huggingface.co is still unreachable from this environment.

### P6-05 — Pipeline: rebuild stale matches; launcher builds the derived tables
- **Status:** tested
- **Dependencies:** P6-03
- **Files changed:** `scripts/process_data.py`, `scripts/bootstrap.py`, `RUN_DEFENSIVE_TWIN.bat`,
  `docs/development/QUICKSTART.md`, `tests/test_integration_pipeline.py`, `tests/test_bootstrap.py`.
- **Found by:** the owner's first local run on `main`. `process_data.py` skipped every match already in the
  store, so a store built by an older pipeline was reused. `materialize_features.py` then failed on a NOT NULL
  `source_observation`, and `validate_data.py` reported 8 failures.
- **Implementation summary:**
  - `stale_reason()` rebuilds a match without `--force` when it has no contract-v2 source lineage, or when it
    was stored from a different pose file than the one now used. The requested pose role is the role of the
    file actually used, so a match without an official sample (1996435) is not rebuilt on every run.
  - `bootstrap.py` gains a `--materialize` stage (all three stages run by default) and stops when the
    download's verification fails. The launcher runs the stage as `[5/6]` before starting the app, so Match
    Studio no longer reports "derived tables not materialized".
- **Tests executed:** `python -m pytest -q` (341 passed, browser tests included). The stale-match test fails
  without the last fix (one rebuild too many) and passes with it. On a copy of this environment's store,
  `process_data.py --pose-source sample` rebuilt 1996435 before the fix and skipped both matches after it.
  `python scripts/bootstrap.py --materialize` exits 0 with every table up to date, and pose features are
  skipped for 1996435 (no pose input).
- **Not run:** the owner's rebuild on the full pose archives; their validate output is still to come.

### P6-06 — Project infrastructure: CI/CD workflows, wiki, issue forms, changelog
- **Status:** tested
- **Dependencies:** P6-03
- **Files changed:** `.github/workflows/ci.yml`, `codeql.yml`, `release.yml`, `wiki.yml`;
  `.github/codeql/codeql-config.yml`; `.github/dependabot.yml`; `.github/ISSUE_TEMPLATE/`; `tools/check_commits.py`;
  `tools/release_notes.py`; `tools/check_docs.py`; `wiki/`; `CHANGELOG.md`; `CONTRIBUTING.md`; `SECURITY.md`;
  `NOTICE.md`; `LICENSE.md`; `README.md`; `docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md`;
  `docs/development/AGENT_WORKFLOW.md`; `docs/README.md`; `tests/test_project_tools.py`; `tests/test_check_docs.py`.
- **Implementation summary:**
  - CI checks the commit subjects of a pull request (`tools/check_commits.py`: at most 72 characters, no
    `fixup!`/`WIP`; merges skipped). CodeQL analyses Python and JavaScript, Dependabot proposes Actions updates
    and Python security updates only, and a pushed `vX.Y.Z` tag on `main` reruns CI and publishes the
    `CHANGELOG.md` section as the release notes.
  - The wiki source is `wiki/` (eleven pages, a sidebar and a footer), published by `wiki.yml`.
    `tools/check_docs.py` checks wiki page links by name and every absolute link to a repository file
    against the tracked tree.
  - Issue forms (bug, task, experiment proposal), a security policy, a notice of what the MIT licence covers
    (`LICENSE.md` is now the plain MIT text), a changelog with an Unreleased section, and a contributor guide.
    Spec 25 describes all of it.
- **Tests executed:** `python -m pytest -q` (341 passed); `ruff format --check .` and `ruff check .`;
  `tools/js_style.py`; `tools/check_docs.py`; `tools/task_register.py check`; `tools/repo_hygiene.py`;
  `tools/release_check.py --competition-readme README.md` (906 words, 1 + 1); `tools/check_commits.py`. Every
  workflow and issue form parses as YAML.
- **Not run on GitHub yet:** the release workflow (no tag exists) and the wiki workflow (the wiki needs its first
  page). The project board and the branch protection ruleset are repository settings for the maintainer.

### P6-07 — Owner decisions, pitch orientation, licence review and wiki reference pages
- **Status:** tested
- **Dependencies:** P6-06
- **Owner decisions (2026-10-11, asked directly in the session):**
  - **P3-06:** the interpretation is approved as a predictive late cue for the pass target, not evidence of
    awareness or perception. P3-06 is now `fully_accepted` (issue #7).
  - **P8-01:** the competition README wording and figure are approved as they are, and the region is USA (final
    24 February 2027, Boston) (issue #6). P8-01 stays `human_review_required`: the pitch video, eligibility,
    the licence review sign-off, the rules re-check and the release tag remain.
  - **Pitch orientation:** +y up in every 2D view (issue #10).
- **Implementation summary:**
  - `pitch.js` (the Lab's 2D pitch and space proxy) and `analysis.js` now project y upwards, as Match Studio,
    Insights and the 3D view already did. The Analysis outline and grid cells start at their top-left corner.
    Display only.
  - `docs/release/DEPENDENCY_LICENCES.md` covers every pinned, transitive and vendored dependency, read from
    package metadata and licence files. All are permissive. `certifi` is MPL-2.0 and used unmodified; NumPy's
    bundled GCC runtime is under the GCC runtime exception.
  - Seven wiki pages:
    - metrics reference, data dictionary, API reference, experiments, decisions, FAQ and roadmap;
    - drafted from the code and records, then reviewed;
    - spot checks against the code: DRS weights, facing gates, the velocity window, the reaction delay, the
      physical thresholds, the pose-confidence formula, the event-window rules, the experiment figures and
      the full route list (21 routes).
  - Writing the API and data pages from the code showed that specs 06 and 23 open with an unbuilt design
    (`/api/v1` routes, eight error codes of which four are sent, planned tables). Both now carry a note at the
    top. The rewrite and the versioning of the legacy `pose_metrics` table are issue #16. Two stale sentences
    were corrected:
    - spec 32's Compare-step rule now matches the code;
    - spec 09 no longer gives "pending full pose data" as the reason DRS has no evaluation.
- **Tests executed:** `python -m pytest -q` (342 passed, browser tests included). `tests/test_pitch_axes.py`
  fails on the old code for the Lab transform and the Analysis tab, and passes now. Also run:
  `ruff format --check .` and `ruff check .`; `tools/js_style.py`; `tools/check_docs.py`;
  `tools/task_register.py check`; `tools/repo_hygiene.py`; `tools/release_check.py --competition-readme
  README.md`. A rendered screenshot of the space proxy and an Analysis space grid was checked by eye.
- **Not done here:** P5-04's analyst study and P5-05's full-archive check (Hugging Face is unreachable from this
  environment) need people or the archives. The repository settings (issue #11) need an admin.

### P5-05 (follow-up) — Full-archive check on the owner's machine
- **Status:** tested (unchanged)
- **Run by:** the owner, 2026-10-11, on commit `09df6eb`. The run was `process_data.py --force`,
  `materialize_features.py`, `validate_data.py` and the Insights one-liner.
- **Actual results:**
  - Both matches were ingested from the full archives:
    - 1925299: 1,540,715 poses and 4,902,560 skeletons;
    - 1996435: 1,571,830 poses and 4,320,150 skeletons.
  - The derived tables were written (`pose_features_25hz`: 4,902,560 and 4,320,150 rows).
  - `validate_data.py` passed without `--allow-partial-pose`.
  - Insights reports `insight_rule_v2` with `pose_status` `full` for both matches and six pose-episode cards. These
    are the three `case_rule_v1` representative cases of each match, the same seeded draw as the reports.
- **Note:** the second match's derived tables record a dirty worktree. A tracked file changed during the
  17-minute run. Derived tables are not experiment evidence, and validation passed.
- **Closes:** issue #9.

### P6-08 — Browsers revalidate every frontend file
- **Status:** tested
- **Dependencies:** P6-07
- **Found by:** the owner. The full-match workspace failed with "The requested module './panels.js' does not
  provide an export named 'setDashboardView'", although `panels.js` has exported it since `0a34cc1`.
- **Root cause:** static files were served with an ETag and Last-Modified but no `Cache-Control`. A browser
  may then reuse a cached file on heuristic freshness without asking the server. After an update it combined a
  new `app.js` with a stale cached `panels.js`.
- **Fix:** `RevalidatedStaticFiles` in `app/server.py` sends `Cache-Control: no-cache` on every static file,
  including 304 responses, and the page does the same. The browser revalidates each file, and an unchanged
  file still answers 304. Spec 05 and the wiki troubleshooting page describe it. The immediate workaround on
  an old version is a reload that bypasses the cache (Ctrl+F5).
- **Tests executed:**
  - `tests/test_static_cache.py`: 6 cases. All fail without the fix and pass with it.
  - Headers checked by hand on a live server: 200, 304 and `/`.
  - `python -m pytest -q`, with the result in the PR.

### P6-08 (follow-up) — Clearing caches poisoned by the old server
- **Status:** tested (unchanged)
- **Found by:** the owner. After pulling the fix the error remained, and the server log showed no `/js/` request.
  The browser was serving every module from entries cached under the old server, which sent no
  `Cache-Control`. It treated them as fresh on heuristic freshness and never asked the server, so the new
  header could not reach it.
- **Correction:** P6-08 named Ctrl+F5 as the workaround. That does not work for the full-match workspace:
  `lab.js` imports `app.js`, and with it `panels.js`, only when the workspace opens. A hard reload bypasses the
  cache only for what loads during the reload. The wiki troubleshooting page now gives the working steps:
  clear the cached files once, or use another port.
- **Verified:** in Chromium with one persistent cache, against the fixed server. A second visit re-requests
  `/js/panels.js` and gets a 304, so a stale copy is never reused once the old entries are gone.

### P6-06 (follow-up) — CodeQL while the repository is private
- **Status:** tested (unchanged)
- **Found by:** the post-merge check-in. CodeQL failed on `main` for `85a344c` with "Code scanning is not enabled
  for this repository". The run for `11fbb91` passed eight minutes earlier. Between the two runs the repository
  became private, and its wiki was turned off. On GitHub Free, code scanning and wikis need a public repository.
- **Change:** `codeql.yml` first checks the visibility with the workflow token. While the repository is private
  it skips the analysis with a notice instead of failing every push and pull request. Spec 25, the wiki CI/CD
  page, the release readiness table and the roadmap record that the repository must be public again for the
  submission.
- **Not changed:** the repository's visibility, which is the owner's decision.

## P9-34 — Build the portal in Pose2Pitch

Deploy the match viewer from the existing repository. The portal needs the
match and replay modules, analytics, archive writer and simulation builder.
Keep the viewer independent of match downloads. Exclude local images, UI
captures, match packages, data stores and local experiment runs. Preserve
the original research history locally. Missing results stay unavailable.
The match data tests and ADR 0008 now cover the former reader references.
Check synthetic playback, the workflow, published files and offline reload.

- **2026-12-17** [Workflow 50051822008](https://github.com/DataKnight1/Pose2Pitch/actions/runs/50051822008)
  built the simulation and published [Pose2Pitch](https://dataknight1.github.io/Pose2Pitch/)
  from branch `feat/portal-actions` at commit `beecc1e`. The branch used a
  temporary Pages permission for the first deployment. After publication the
  environment allowlist returned to `main` alone. Merge through review before
  publishing future changes from main.
- **Verification** The live HTML, service worker and notices matched the
  downloadable archive byte for byte. All 143 simulation records passed
  integrity and privacy checks. Chromium reloaded offline at 1366 and 390 px.
  During entry the clock held at 3200 ms and vertical scroll stayed at zero.
  Skip and reduced motion worked with no page errors. Physical devices remain
  unverified. Checks passed for format, lint, documentation, JavaScript,
  commit subjects on the deployment branch, repository hygiene and release.
- **Scope** The publication branch excludes newer local screenshots and
  private experiment runs. Those records remain unchanged in the research
  workspace. Do not publish the research branch or its local commit history.
- **Browser follow-up** The full deployment-branch run passed 493 checks
  and failed the scrolling layout's fullscreen assertion after a fixed delay.
  The isolated test and two complete fullscreen cycles on the live offline
  portal passed. The test now waits for the application's fullscreen event
  handler and two animation frames before checking the docked state. All 24
  match-page, portal-unit and model-register checks then passed. This changed
  test synchronization only. The full suite was not repeated.
