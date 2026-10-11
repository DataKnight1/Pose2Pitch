# Release readiness (P8-01) — updated 2026-10-11

Assessed against `docs/spec/20_SUBMISSION_CHECKLIST.md`. Status values:

- **met**: evidence linked;
- **partial**;
- **blocked**: needs the full pose archives;
- **human**: a decision or action only a person can take;
- **open**: work remains.

Automated checks: `python tools/release_check.py` (current tree and **full Git history**,
licence, pinned requirements, optional competition-README limits). It also runs in CI.

**Overall:** the headline question now has pre-registered results on both matches.
Movement shows small, partly negative effects; pass choice shows a strong late cue.
The competition README (the root `README.md`, within the limits) was approved by the owner
on 2026-10-11, and the region is USA. The remaining items need a person: the pitch video,
the licence review sign-off, eligibility and the rules re-check (issue #6).

## Competition compliance

| Item | Status | Evidence / action |
|---|---|---|
| Region selected and eligibility confirmed | region met; eligibility human | USA (final 24 February 2027, Boston), selected by the owner on 2026-10-11 (issue #6); eligibility is confirmed with the organisers |
| Only allowed SkillCorner data used | met | `docs/data/SKILLCORNER_DATA_AUDIT.md`; pinned revision; verified hashes in `source_files` |
| No external broadcast video | met | AGENTS.md §1.1; no video code paths |
| No external tracking/event/scouting labels | met | inputs are limited to `source_files` roles |
| Player faces and club logos omitted unless approved | partial / human | optional UI-only assets, gitignored, never in analytics (`config/visual_assets.json`); decide whether they appear in the pitch video |
| All tools open-source | met | Python + DuckDB + FastAPI + vendored Three.js; no Node/npm |

## Repository

| Item | Status | Evidence / action |
|---|---|---|
| Public GitHub repository | human | `DataKnight1/Pose2Pitch` was public and GitHub detects the MIT licence, but it was made private on 2026-10-11 (checked 14:11 UTC); the rules require it public at submission (spec 01) |
| `LICENSE.md` exists | met | `release_check.py` |
| No raw competition data committed | met | `repo_hygiene.py` (tree) and `release_check.py` (full history): clean |
| No secrets/credentials | met | same checks (token and key patterns over tree and history) |
| Clean file structure | met | ADR-0006 as-built architecture |
| Lockfiles committed | met | every `requirements*.txt` line pinned (`release_check.py`); no hash-locked lockfile |
| `AGENTS.md` and methodology docs current | met | specs updated with each change; `docs/IMPLEMENTATION_STATUS.md` |
| Releases/tags identify the final version | human | tag at submission |
| Review the 3 MB bundled reader page (`web/readers/Dynamic_Events_Explorer.html`, initial release) for provenance and licence | met | both reader pages and `LICENSE` are byte-identical (git blob ids) to `viz_tools/` and `LICENSE` in SkillCorner/opendata at the pinned revision `4340d27`: SkillCorner's own tools, MIT. `tests/test_readers.py` fails if they change |

## Reproducibility

| Item | Status | Evidence / action |
|---|---|---|
| Fresh clone tested | met | clone without data: 263 tests, register, hygiene and ruff pass (`EXECUTION_RECORD.md`, P8-01) |
| Official data acquisition documented | met | README (Reproduce) and the project guide's quick start; `scripts/download_data.py` |
| Hash/manifest verification works | met | `tests/test_download.py`; real run recorded in `data_inventory.json` |
| Both pose matches process successfully | met | both verified archives ingested at full resolution; strict validation and retention audit passed (`artifacts/audit/pose_retention_full_audit.json`) |
| Headline experiment reruns from documented command | met | `python scripts/run_pose_evidence.py` (gated chain); every experiment ran on a clean commit |
| Dashboard launches from clean environment | met | `python -m app.server`; browser tests in CI |

## Methodology

| Item | Status | Evidence / action |
|---|---|---|
| Pose coverage and missingness reported | met | `exp_20261010_pose_coverage_v01` (98.3 % of detected player-frames); missingness-bias sections in both pose experiments |
| Uncertainty handled explicitly | met | p90 gates (facing_v2, quality, case rule); bootstrap CIs; spec 31 uncertainty policy |
| Tracking-only benchmark included | met | `exp_20261010_reachability_xy_baseline_v02`, `exp_20261010_pass_choice_xy_v01` |
| Pose-aware method compared fairly | met (with one disclosed defect) | nested comparisons on identical anchor and decision sets; ablation analysis C mixed area estimators as run; a post-hoc like-for-like check is reported and S3 is judged not met |
| Split prevents obvious temporal leakage | met | leave-one-match-out; causal velocity; train-only calibration |
| DRS version/weights documented | met | spec 09 (drs_v0_3); UI names the core variant |
| Case-study selection rule documented | met | spec 27 `case_rule_v1` |
| Two-match limitation explicit | met | README, reports, experiment READMEs |
| No medical claims | met | reports' "not claimed" list |

## Dashboard

| Item | Status | Evidence / action |
|---|---|---|
| Selected-player info from SkillCorner metadata | met | `players` table (SOURCE) |
| Kit colours from SkillCorner metadata | met | match JSON `home_team_kit` / `away_team_kit.jersey_color` → `teams` table → `pitch.js`, `match3d.js`, `analysis.js` (neutral fallback only when absent) |
| Synthetic reconstruction clearly labelled | met | header source line: "synthetic reconstruction, not video" (`artifacts/ui/readiness-labels.png`) |
| Missing pose visible, not fabricated | met | "NO POSE" labels, body coverage counter, pose-unavailable states |
| Metric confidence/quality visible | met | DRS note shows facing status and agreement; Analysis tab shows versions and limitations |
| Event fields null when not applicable | met | EPV/pressure null outside `player_possession` (validator check) |
| `DRS-core` and context variants distinguished | met | the note names `drs_v0_3-core` and whether a context variant was computed |

## Competition README and pitch

| Item | Status | Evidence / action |
|---|---|---|
| ≤ 1000 words, ≤ 2 figures/tables | met (draft) | the root `README.md` is now the competition README: 906 words, 1 table + 1 figure (`release_check.py --competition-readme README.md`, enforced in CI). The former project README is `docs/development/PROJECT_GUIDE.md` |
| Sporting question, method, result without overclaiming, commands, credit, limitations, links | met | drafted from the experiment records (every number traceable to an experiment README); wording and figure approved by the owner on 2026-10-11 (issue #6) |
| One-minute pitch | human | — |

## Final safety audit

| Item | Status |
|---|---|
| Search Git history for large/raw files | met (`release_check.py`; largest blobs are 3.0 MB and 1.8 MB, both pre-existing, neither data) |
| Search repository for tokens/secrets | met (tree and history) |
| Dependency licence review | partial: review done, owner sign-off ([dependency licences](DEPENDENCY_LICENCES.md): all permissive; no GPL or AGPL code shipped) |
| Competition rules checked on submission day (deadline 18 December 2026) | human |
