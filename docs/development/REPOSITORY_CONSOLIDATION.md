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
