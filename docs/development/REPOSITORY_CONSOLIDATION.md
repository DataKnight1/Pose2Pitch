# Repository consolidation — 2026-10-10

A one-off cleanup of repository architecture, documentation and the agent workflow,
done before further model development. It runs on the branch `claude/repo-cleanup`,
which starts from `claude/keen-davinci-oxjxyb` at `549a634` (the merge of the
insight-first UX branch into the research branch). It does not touch `main`.

**Safeguards.**

- Raw data, experiment records, data manifests, checksums, pre-registrations and
  recorded limitations are not modified. Superseded runs and negative results are kept.
- Metric formulas, hypotheses, outcomes and criteria do not change.
- API contracts, UI behaviour, CLI commands and the Windows launcher do not change.
- No new dependencies are added.
- Each step is a separate commit, validated before the next one.

## A. Inventory

Every tracked file is classified in
[FILE_INVENTORY_2026-10-10.md](FILE_INVENTORY_2026-10-10.md), with its incoming
references and the action taken.

| Class | Files |
|---|---:|
| ACTIVE_REQUIRED | 247 |
| ACTIVE_SUPPORTING | 35 |
| GENERATED | 37 |
| SUPERSEDED_HISTORICAL | 37 |
| DUPLICATE | 3 |
| OBSOLETE | 11 |
| UNKNOWN_NEEDS_REVIEW | 1 |
| **total** | **371** |

**Findings.**

1. **Three overlapping agent contracts.**
   - `AGENTS.md`, `docs/spec/AGENTS_SPEC.md` (also titled "AGENTS.md — Mandatory
     Instructions") and `docs/spec/19_AI_AGENT_PLAYBOOK.md` all claim authority.
   - They disagree on player photos and club logos. AGENTS.md permits UI-only local
     assets; AGENTS_SPEC forbids integrating them at all.
   - The execution procedure (task register, execution record, evidence format) was
     written down only in `delivery/TASK_REGISTER.md` and in the execution record.
2. **Architecture documents describe a design that was never built.**
   - Specs 05, 12, 13, 15 and 24 prescribe React/TypeScript, a `src/defensive_twin`
     package, a Parquet feature store, `uv`/`pnpm` lockfiles, `configs/*.yaml`, mypy
     and Pydantic.
   - Spec 07 lists `uv run defensive-twin …` commands that do not exist.
   - ADR-0006 recorded the as-built decision, but the specs still read as current
     (two of them carried only a banner).
3. **The experiment-store spec does not match the experiments.**
   - Spec 11 and `experiments/README.md` describe `experiments/runs/<id>/` with
     `params.yaml`, `environment.txt`, `artifacts/`, a DuckDB index and optional MLflow.
   - The real records are `experiments/<id>/` with `README.md`, `run.json`,
     `params.json`, `data_manifest.json`, `environment.json` and `metrics.json`, plus
     `smoke/`, `posthoc/` and arm sub-folders (`app/experiment.py`).
   - `experiments/runs/` is empty and nothing writes to it.
4. **Roadmap vs. register.**
   - Spec 17 is the September plan: phases, weeks and Parquet exits.
   - `delivery/TASK_REGISTER.md` reconciled that plan once, but its blocker table
     still reports the Hugging Face block that the full-archive runs have since
     resolved.
   - `docs/IMPLEMENTATION_STATUS.md` says that no case study is eligible and that no
     pose finding exists. Both statements are contradicted by the recorded evidence
     (P7-01, P2-07, P3-06).
5. **Stale manifest and debug artefacts.**
   - `PROJECT_FILE_MANIFEST.txt` lists 108 `repository-relative` paths, including
     `__pycache__` files.
   - Nine one-off debug screenshots are produced by no script and cited nowhere.
   - Twenty-two initial-release screenshots and four reports from the pre-ux_v2
     layout are superseded by `artifacts/ui/ux_v2/legacy-checks.json`, which re-ran
     the same checks against the Research Lab.
   - `docs/reference-dashboard.png` (1.8 MB) is an uncited concept render. It shows
     invented values next to named real players.
   - `artifacts/pose-retention-audit.json` repeats the P1-03 evidence file.
6. **Code.**
   - Seven definitions have no caller anywhere:
     - `app/db.py::table_exists`;
     - `app/evaluation.py::blocks_of`;
     - `app/metrics.py::{distance3, circular_difference_deg, compact_skeleton, NearestContext}`;
     - `scripts/process_data.py::count_csv_rows`.
   - The rule for "which experiment run counts as evidence" exists in four variants
     (`insights._load`, `reports._evidence_run`, the inline loaders in
     `reports._experiment_results` and `episodes._held_out_coverage`). They check
     different conditions: superseded, dirty worktree, smoke.
   - Other repeated helpers were reviewed and kept (section E).
7. **Checks.**
   - Before the cleanup there were no broken Markdown links. This is mainly because
     the documents use backticked paths rather than links, so nothing checked them.
   - The task register validated evidence paths only for done tasks.
   - No check covered documentation structure.

## B. Target structure and mapping

**Authoritative hierarchy** (one role per file):

| File | Role |
|---|---|
| `AGENTS.md` | mandatory agent instructions: competition, scientific, security and reproducibility rules |
| `docs/development/AGENT_WORKFLOW.md` | execution procedure: intake, order of work, quality gates, evidence, reporting |
| `delivery/tasks.json` | live task backlog (status, dependencies, evidence) |
| `delivery/EXECUTION_RECORD.md` | progress and evidence log |
| `tools/task_register.py` | task validation (`check`, `board`, `ready`) |

**Documentation sections.**

- `docs/README.md` is the single index. It links every document by section: product,
  data, architecture, research, development, release.
- The numbered specifications stay in `docs/spec/` and the ADRs in `docs/spec/adr/`.
  Their paths are stable identifiers ("spec 27", "ADR-0004"). Code docstrings cite
  them, and two API payloads return them (`claim_policy` in `/api/insights`, the
  ADR link in `/api/matches/{id}/meta`), so moving them would change API output.
- All other documents move into the section folder for their audience.
- Superseded material goes to `docs/archive/`.

**Source → destination.**

| Before | After | Note |
|---|---|---|
| `docs/audit/EXECUTION_RECORD.md` | `delivery/EXECUTION_RECORD.md` | hierarchy |
| `delivery/TASK_REGISTER.md` | `delivery/README.md` | register guide; blockers refreshed; roadmap table moved to the archived roadmap |
| `docs/spec/AGENTS_SPEC.md` | merged into `AGENTS.md` | then removed |
| `docs/spec/19_AI_AGENT_PLAYBOOK.md` | merged into `docs/development/AGENT_WORKFLOW.md` | then removed |
| `docs/spec/17_ROADMAP.md` | `docs/archive/17_ROADMAP.md` | historical plan with a phase → task reconciliation |
| `docs/audit/SKILLCORNER_DATA_AUDIT.md` | `docs/data/SKILLCORNER_DATA_AUDIT.md` | |
| `docs/DATA_SOURCES.md` | `docs/data/DATA_SOURCES.md` | URLs corrected to the pinned revision |
| `docs/audit/ARCHITECTURE_AUDIT.md` | `docs/architecture/ARCHITECTURE_AUDIT.md` | P0-01 snapshot |
| `docs/ux/UX_AUDIT.md`, `docs/ux/HUMAN_EVALUATION.md` | `docs/product/` | |
| `articles/*` | `docs/research/articles/*` | |
| `docs/QUICKSTART.md`, `docs/audit/BASELINE_REPORT.md` | `docs/development/` | |
| `docs/audit/RELEASE_READINESS.md` | `docs/release/RELEASE_READINESS.md` | |
| `docs/UI_REPAIR_NOTES.md` | `docs/archive/UI_REPAIR_NOTES.md` | |

**Rewritten as built** (decision history preserved in ADR-0006):

- specs 05, 07, 11, 12, 13, 14, 15, 24, 25 and 26;
- `experiments/README.md`;
- the ADR index.

**Removed** (recoverable from `549a634`):

- `PROJECT_FILE_MANIFEST.txt`;
- `docs/reference-dashboard.png`;
- `experiments/runs/.gitkeep`;
- `artifacts/pose-retention-audit.json`;
- 35 superseded or orphaned files under `artifacts/ui/`.

**Kept unchanged:**

- `app/`, `web/`, `scripts/`, `tools/` and `tests/` keep their layout, so commands,
  imports and the launcher keep working;
- `experiments/<id>/`;
- `artifacts/` evidence that tasks or documents cite.

**New:**

- `docs/README.md`;
- `docs/development/AGENT_WORKFLOW.md`;
- `artifacts/README.md`;
- `tools/check_docs.py` with `tests/test_check_docs.py`.

## C. Documentation consolidation

**Agent instructions.**

- `AGENTS.md` is now the only normative contract. It keeps every rule from the former
  `AGENTS.md` and `docs/spec/AGENTS_SPEC.md`:
  - competition boundary;
  - data and analytics rules;
  - forbidden shortcuts;
  - definition of done;
  - naming, implementation order and lineage labels.
- New explicit sections cover scientific integrity (pre-registration, immutable
  records, claim ladder, no status resets), the authoritative hierarchy, stop
  conditions, and a map from the former rule numbers that older ADRs cite.
- The photo/logo conflict is resolved this way: local photos and logos supplied by
  the user may be imported as UI-only, gitignored assets. They are never downloaded,
  committed, required or used analytically, and the competition deliverable omits
  them unless the organisers approve.
- The procedure (intake, reading order, invariants, experiments, docs mapping,
  quality gates, status vocabulary, execution-record format, self-review, reporting,
  Git) lives in `docs/development/AGENT_WORKFLOW.md`.

**Architecture and specifications** were rewritten as built:

- spec 05: the module map in three layers, frontend modules, storage and API boundary;
- spec 07: the real raw layout and commands; the planned 25 Hz table marked as not built;
- spec 11: the real experiment records and the single evidence rule;
- spec 12: the real tree;
- spec 13: real tooling;
- spec 14: a release gate of commands that exist;
- spec 15: the real clean-room sequence;
- spec 24: `config/settings.json`;
- spec 25: the CI checks;
- spec 26: no Parquet or React targets.

The original React/TypeScript, `src/`, Parquet, `uv`/`pnpm`, YAML, Pydantic and
mypy design is preserved as a table in ADR-0006. ADR bodies are not rewritten; the
ADR index records how far 0001 and 0003 were realized.

**Roadmap vs. register.**

- Spec 17 moved to `docs/archive/17_ROADMAP.md`, unchanged, with a table that maps
  each phase to its tasks and their live status, and says where the plan was not
  followed.
- `delivery/README.md` gives the current state and refreshed constraints.
- No task status changed. A new task, P6-02, records this work.
- Two stale task notes and two contradicted statements in
  `docs/IMPLEMENTATION_STATUS.md` now cite the recorded evidence.

**Experiment store.** Spec 11 and `experiments/README.md` now describe
`experiments/<id>/` with JSON records and the `smoke/`, `posthoc/` and arm
sub-folders. The unused `experiments/runs/` was removed.

## D. Safe cleanup

**Deleted: 41 files.** Every one was re-checked for references immediately before
deletion; all remain in history at `549a634`.

- `PROJECT_FILE_MANIFEST.txt`;
- `docs/spec/AGENTS_SPEC.md` and `docs/spec/19_AI_AGENT_PLAYBOOK.md` (merged);
- `docs/reference-dashboard.png`;
- `experiments/runs/.gitkeep`;
- `artifacts/pose-retention-audit.json`;
- 35 files in `artifacts/ui/`: 9 orphan debug screenshots, plus 22 screenshots and
  4 reports from the pre-ux_v2 layout.

**Kept on purpose:**

- every experiment record, including the superseded v01 and all smoke and post-hoc
  runs;
- every audit, manifest and report;
- every screenshot that a task, the execution record, a spec or the UX audit cites,
  including the "before" set.

New verification screenshots are gitignored unless cited (`artifacts/README.md`).

**Needs human review (not deleted):** `web/readers/Dynamic_Events_Explorer.html`, a
3 MB vendored page whose provenance and licence are open in
`docs/release/RELEASE_READINESS.md`.

## E. Code organization

**Refactored, with evidence:**

- **One evidence rule** (`app/experiment.py::load_evidence_run`) replaces four
  variants that checked different conditions. For every committed record, the
  outputs were compared as JSON before and after and were byte-identical: held-out
  results, held-out coverage, pose status and all Insights cards.
- **Dead code** removed: seven definitions with no caller anywhere in the repository.
- **CLI safety:**
  - three experiment runners started a real run on `--help`;
  - all command lines now answer `--help`;
  - `tests/test_cli_help.py` checks that `--help` changes nothing tracked.

**Reviewed and kept** (no concrete defect; consolidating would be cosmetic):

- small helpers repeated across modules with different semantics: `_rows`,
  `_materialized` (dict vs set), `_finite`, and in JavaScript `fmt` (different
  defaults) and `clockLabel`;
- private cross-module imports of `services._pose_source`, `_home_team_side` and
  `period_clocks` by `episodes`, `insights` and `analytics_api`. They are a coupling
  to watch, but they are stable;
- duplication between experiment runners and `app/` helpers (`per_decision`). Run
  records cite that code by commit;
- JavaScript: no unreferenced functions; every exported symbol is used.

The layering is clean: the 17 pure-analytics modules do no I/O, and no pure module
imports a store-access or HTTP module.

## F. Validation (on the final commit)

| Check | Result |
|---|---|
| `python -m pytest -q` (Playwright installed) | 325 passed |
| CI browser job list (6 files) | 30 passed |
| fresh venv with `requirements.txt` + ruff only (CI `checks` job) | 295 passed, 24 skipped (browser) |
| fresh clone without data | 325 passed |
| `python -m ruff check .` (ruff 0.6.9, pinned) | clean |
| `tools/repo_hygiene.py`, `tools/release_check.py` | OK (tree and full history) |
| `tools/task_register.py check` | OK: 34 tasks; evidence paths exist and are tracked; every done task is in the record |
| `tools/check_docs.py` | OK: 0 broken links or anchors, 0 stale paths, structure valid |
| `scripts/validate_data.py --allow-partial-pose` (store rebuilt here: tracking, events, phases, official pose sample) | OK, PARTIAL. Strict mode fails as designed: the full archives are on Hugging Face, which this environment cannot reach |
| API comparison `549a634` vs cleanup head, same store | 108/108 identical: static files, core and analytical endpoints at two times in both periods, reports, episodes (pose and XY), episode pose, insights, provenance, readers, error cases. The report's own `lineage.code.git_commit` is excluded |
| live checks vs cleanup server | `verify_ux`, `verify_ui`, `verify_workspace`, `verify_analysis`, `verify_period_clock`, `verify_team_pose` passed. `verify_readers` is intermittent on both versions (cleanup head 2/4, `549a634` 1/4); this is pre-existing, see P5-04 |
| `verify_ux` metrics, both versions | identical checks; 60.2 fps playback; insight → episode 0.88 s vs 0.89 s |
| Windows launcher | `RUN_DEFENSIVE_TWIN.bat`, `scripts/bootstrap.py`, `requirements*.txt`, `config/` and `web/` are byte-identical to `549a634` |
| experiment records | byte-identical to `549a634` |

## G. Delivery

**Trees** (top two levels, tracked files):

```text
BEFORE
549a634: 371 tracked files
.github/                             2
  workflows/                           2
app/                                36
articles/                            3
artifacts/                          73
  audit/                               3
  manifests/                           1
  reports/                             4
  ui/                                 64
config/                              2
data/                                4
  cache/                               1
  processed/                           1
  raw/                                 1
delivery/                            2
docs/                               54
  audit/                               5
  spec/                               42
  ux/                                  2
experiments/                        60
  exp_20261010_pass_choice_xy_v01/    21
  exp_20261010_pose_coverage_v01/     11
  exp_20261010_pose_reachability_ablation_v01/  12
  exp_20261010_reachability_xy_baseline_v01/   6
  exp_20261010_reachability_xy_baseline_v02/   6
  runs/                                1
logs/                                1
scripts/                            27
  experiments/                         7
tests/                              42
  fixtures/                            2
tools/                               3
web/                                51
  assets/                             14
  css/                                 4
  js/                                 28
  readers/                             4
.gitignore
AGENTS.md
CODE_OF_CONDUCT.md
CONTRIBUTING.md
LICENSE.md
PROJECT_FILE_MANIFEST.txt
README.md
RUN_DEFENSIVE_TWIN.bat
requirements-dev.txt
requirements.txt
ruff.toml

AFTER
HEAD (claude/repo-cleanup): 338 tracked files
.github/                             2
  workflows/                           2
app/                                36
artifacts/                          38
  audit/                               3
  manifests/                           1
  reports/                             4
  ui/                                 29
config/                              2
data/                                4
  cache/                               1
  processed/                           1
  raw/                                 1
delivery/                            3
docs/                               57
  architecture/                        1
  archive/                             2
  data/                                2
  development/                         5
  product/                             2
  release/                             1
  research/                            3
  spec/                               39
experiments/                        59
  exp_20261010_pass_choice_xy_v01/    21
  exp_20261010_pose_coverage_v01/     11
  exp_20261010_pose_reachability_ablation_v01/  12
  exp_20261010_reachability_xy_baseline_v01/   6
  exp_20261010_reachability_xy_baseline_v02/   6
logs/                                1
scripts/                            27
  experiments/                         7
tests/                              44
  fixtures/                            2
tools/                               4
web/                                51
  assets/                             14
  css/                                 4
  js/                                 28
  readers/                             4
.gitignore
AGENTS.md
CODE_OF_CONDUCT.md
CONTRIBUTING.md
LICENSE.md
README.md
RUN_DEFENSIVE_TWIN.bat
requirements-dev.txt
requirements.txt
ruff.toml
```

**Change inventory** (`git diff --find-renames 549a634`):

| Kind | Count | What |
|---|---:|---|
| deleted | 41 | see D |
| added | 8 | `docs/README.md`, `docs/development/{AGENT_WORKFLOW, REPOSITORY_CONSOLIDATION, FILE_INVENTORY_2026-10-10}.md`, `artifacts/README.md`, `tools/check_docs.py`, `tests/test_check_docs.py`, `tests/test_cli_help.py` |
| moved | 15 | see the mapping in B (`delivery/TASK_REGISTER.md` → `delivery/README.md` and `docs/DATA_SOURCES.md` → `docs/data/` were also rewritten) |
| modified | 52 | rewritten specs, reference updates, the evidence-rule refactor, dead code, CLI parsers |
| tracked size | 19.7 → 11.6 MB | |

**Migration notes.**

| If you used | Use now |
|---|---|
| `docs/spec/AGENTS_SPEC.md`, `docs/spec/19_AI_AGENT_PLAYBOOK.md` | `AGENTS.md` (rules) and `docs/development/AGENT_WORKFLOW.md` (procedure) |
| `docs/audit/EXECUTION_RECORD.md` | `delivery/EXECUTION_RECORD.md` |
| `delivery/TASK_REGISTER.md` | `delivery/README.md` (the reconciliation table is in `docs/archive/17_ROADMAP.md`) |
| `docs/audit/SKILLCORNER_DATA_AUDIT.md`, `docs/DATA_SOURCES.md` | `docs/data/` |
| `docs/audit/ARCHITECTURE_AUDIT.md` | `docs/architecture/` |
| `docs/audit/BASELINE_REPORT.md`, `docs/QUICKSTART.md` | `docs/development/` |
| `docs/audit/RELEASE_READINESS.md` | `docs/release/` |
| `docs/ux/*` | `docs/product/` |
| `articles/*` | `docs/research/articles/` |
| `docs/spec/17_ROADMAP.md`, `docs/UI_REPAIR_NOTES.md` | `docs/archive/` |
| AGENTS.md "rule N" | the mapping table at the end of `AGENTS.md` |
| `artifacts/pose-retention-audit.json` (default output of `audit_pose_retention.py`) | `artifacts/audit/pose_retention_audit.json` |
| `experiments/runs/` | `experiments/<experiment_id>/` (it always was) |

Unchanged:

- every command, import path, API route and payload;
- the launcher;
- the numbered spec paths and ADR paths;
- experiment ids and records.

New gates to run: `python tools/check_docs.py`, plus the stronger
`python tools/task_register.py check`. Both run in CI. A new document must be linked
from `docs/README.md`.

**Open items** (not changed here; each needs a decision or full data):

1. **Insights with the full archives.** `insight_rule_v1` lists every
   pose-inspectable episode. With full pose, about 850 engagements per match carry
   pose: about 1,700 episode cards, and roughly 100 s for the first
   `/api/insights` build at the 61 ms per light bundle measured on the sample store.
   The Insights hero caption also hard-codes "none meets the pre-declared case-study
   gate", which is true for the sample store but not for the full archives (155 and
   183 engagements meet `case_rule_v1`). A deterministic, pre-declared fix exists:
   show the `case_rule_v1` representative case studies (3 per match, seeded), the
   same rule as the reports. It changes the product curation rule, so it is left to
   the owner.
   *Resolved after this report:* the owner approved the fix, implemented as
   `insight_rule_v2` (task P5-05).
2. **`verify_readers.py`** is intermittent on the final Events Explorer reload, on
   both the merge commit and the cleanup head (pre-existing).
   *Resolved after this report (task P6-04):* a lost `change` event on cached reloads
   (fixed in `web/js/readers.js`) and a race in the script itself; 8 of 8 runs now pass.
3. **Python version text.** `RUN_DEFENSIVE_TWIN.bat` asks for "Python 3.10+", but
   the pinned NumPy 2.3 needs 3.11 or newer. Left unchanged to avoid touching the
   launcher; the specs now state 3.11+.
   *Resolved after this report:* the launcher now requires and checks Python 3.11+
   (commit b28eff1; see the execution record follow-up).
4. **Human reviews:** P3-06 (interpretation), P5-04 (analyst study), P8-01 (release
   items, including the vendored Events Explorer page).
