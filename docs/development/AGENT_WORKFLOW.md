# Agent workflow — execution procedure

How an agent (or a human contributor) carries out a task. The rules this procedure
serves are in [`AGENTS.md`](../../AGENTS.md). This document replaces two former specs in
`docs/spec/`: `AGENTS_SPEC.md` (change protocol, reading order, report conventions) and
`19_AI_AGENT_PLAYBOOK.md`.

## 0. Orient

```bash
python tools/task_register.py board     # every task with status and dependencies
python tools/task_register.py ready     # tasks whose dependencies are done
```

Read the latest handoff or session section of
[`delivery/EXECUTION_RECORD.md`](../../delivery/EXECUTION_RECORD.md) and the current
state in [`docs/IMPLEMENTATION_STATUS.md`](../IMPLEMENTATION_STATUS.md). The document
map is [`docs/README.md`](../README.md).

## 1. Intake

Work on a task from `delivery/tasks.json`. If a request has no task, add one with an id
in the right phase, dependencies and status `ready`. Write a short plan:

```text
Goal
Task id and dependencies
Files likely affected
Source/data dependencies and lineage
Competition constraints
Metric / model / experiment version (if any)
Tests required
Expected output and evidence paths
```

Classify the task: `DOCS`, `DATA_INGEST`, `SCHEMA`, `SYNC`, `POSE_GEOMETRY`, `METRIC`,
`EXPERIMENT`, `API`, `UI`, `REPRODUCIBILITY`, `REPO`.

## 2. Read the minimum authoritative context

Always read `AGENTS.md`. For data, metric or pose work, also read, in this order:

1. [01 Competition rules](../spec/01_COMPETITION_RULES.md);
2. [02 Source registry](../spec/02_SOURCE_REGISTRY.md);
3. [06 Data contracts](../spec/06_DATA_CONTRACTS.md);
4. [08 Pose analytics](../spec/08_POSE_ANALYTICS.md);
5. [09 Defensive metrics](../spec/09_DEFENSIVE_METRICS.md);
6. the relevant [ADRs](../spec/adr/README.md).

For schema or metric work, inspect the official SkillCorner schema (the upstream
`README.md` and `data/bodypose/README.md` at the pinned revision) and the
[data audit](../data/SKILLCORNER_DATA_AUDIT.md) before coding.

## 3. Establish invariants, then build the smallest vertical slice

Write the invariants as tests before or alongside the code. Example for orientation:

```text
- output null if the facing sign is unresolved
- angles use the documented wrap convention
- source joints must pass the quality gate
- no pose interpolation hidden from the caller
```

Follow the implementation order in AGENTS.md §5:

```text
source fixture -> pure function -> typed output -> unit test -> store/query -> API -> UI
```

Synthetic edge cases to cover where they apply:

- a zero-length vector, an angle near ±180°, one missing shoulder, all pose missing;
- high uncertainty, a substitution, a period boundary (the clock repeats);
- a tracking sample that is exact vs. one that is interpolated.

The official-format synthetic fixture is `tests/fixtures/skillcorner_like.py`. Validate
on the real data locally; never commit it.

## 4. Experiments

1. Copy `experiments/TEMPLATE.md` to `experiments/exp_YYYYMMDD_<slug>_vNN/README.md`.
   Commit the hypothesis, eligibility, baseline, metrics, splits and success criteria
   **before** running on evidence data.
2. Validate the harness on synthetic worlds: it must find a planted effect and must not
   manufacture one from noise.
3. Run through `app/experiment.py::ExperimentRun`, which writes `run.json`,
   `params.json`, `data_manifest.json`, `environment.json` and `metrics.json`.
   - A pipeline check on partial data goes to `smoke/` with `not_evidence: true`.
   - A post-hoc analysis goes to `posthoc/` and is labelled exploratory.
4. Evidence runs execute on a clean commit. Evidence scripts refuse a partial-pose
   store. Never overwrite a completed record: fix a defect with an erratum and a new
   `_vNN`. The superseded run stays.
5. Append results to the README under the pre-registration (never edit the plan),
   update `experiments/registry.md`, and cite the run in the task's evidence.
6. Running a runner (`scripts/experiments/run_*.py`, `posthoc_*.py`) rewrites its
   record in the working tree. That is how reproducibility is checked: re-run on a
   clean commit and compare with `git diff`. Restore with
   `git checkout -- experiments/`, and never commit an overwritten record. Use
   `--help` to inspect a runner; `tests/test_cli_help.py` guarantees it starts nothing.

The record contract is [spec 11](../spec/11_EXPERIMENT_STORE.md); the claim ladder is
[spec 27](../spec/27_ANALYTICAL_REPORTING.md).

## 5. Keep documentation in step

| Change | Update |
|---|---|
| source or schema | `docs/spec/02_SOURCE_REGISTRY.md`, `docs/spec/06_DATA_CONTRACTS.md` |
| pipeline stage or CLI | `docs/spec/07_DATA_PIPELINE.md`, the project guide's quick start (`docs/development/PROJECT_GUIDE.md`), and `README.md` (Reproduce) when the reproduction commands change |
| competition-facing claims or results | `README.md`, which must stay within 1000 words and 2 figures/tables (`python tools/release_check.py --competition-readme README.md`) |
| pose formula | `docs/spec/08_POSE_ANALYTICS.md` |
| DRS or defensive metric | `docs/spec/09_DEFENSIVE_METRICS.md` or `docs/spec/31_REACHABILITY_AND_AWARENESS_METRICS.md`; new `metric_version`; note the previous version |
| experiment | its README and `experiments/registry.md` |
| API response | `docs/spec/23_API_CONTRACT.md` |
| UI semantics or lineage | `docs/spec/22_UI_DATA_LINEAGE.md`, `docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md` |
| architecture, storage, sync, metric semantics, weights | an ADR plus `docs/spec/05_ARCHITECTURE.md` |
| a new document | a link in `docs/README.md` (enforced by `tools/check_docs.py`) |

## 6. Quality gates

Run before every commit that changes code, data contracts or documentation:

```bash
python -m pytest -q                      # unit, contract, integration, scientific, browser (with Playwright)
ruff format --check . && ruff check .    # formatting, lint, docstrings, type annotations
python tools/task_register.py check      # statuses, dependencies, evidence paths, record coverage
python tools/check_docs.py               # links, path references, docs structure, wiki links
python tools/js_style.py                 # JavaScript descriptions and 120-column code lines
python tools/repo_hygiene.py             # no data, large files or secrets tracked
python tools/release_check.py            # clean tree and history, licence, pinned requirements
python tools/check_commits.py            # commit subjects: at most 72 characters, no fixup!/WIP
```

With a processed store, also run:

```bash
python scripts/validate_data.py          # add --allow-partial-pose only for a labelled partial store
```

For UI changes, run the live checks against a running server (`python -m app.server`):

```bash
python scripts/verify_ux.py --url http://127.0.0.1:8000
python scripts/verify_ui.py --url http://127.0.0.1:8000
```

Browser tests need `pip install -r requirements-dev.txt` and a Chromium for Playwright.
CI (`.github/workflows/ci.yml`) runs the same gates without competition data.

## 7. Record status and evidence

**Status vocabulary** (`delivery/tasks.json` → `status_vocabulary`):

```text
not_started → ready → in_progress → implementation_complete → tested
  → scientifically_validated → human_review_required → fully_accepted      (+ blocked)
```

- `tested` means the listed commands ran and passed. It never implies scientific
  validity.
- `scientifically_validated` needs an experiment record with out-of-sample evidence.
- `fully_accepted` needs a recorded human approval.
- Never move a task backwards to make the register pass, and never mark blocked
  research complete.

Every task at or beyond `implementation_complete` lists `evidence`: tracked,
repository-relative paths. `tools/task_register.py check` verifies that they exist and
that the execution record has an entry for the task.

**Execution record entry** (append to `delivery/EXECUTION_RECORD.md`):

```markdown
### <task id> — <name>
- **Status:** <status in tasks.json>
- **Dependencies:** <ids>
- **Files inspected:** …
- **Files changed:** …
- **Implementation summary:** …
- **Tests executed:** <exact commands>
- **Actual results:** <counts, failures, numbers — not adjectives>
- **Data-quality findings:** …
- **Scientific limitations:** …
- **Evidence paths:** …
- **Next task:** …
```

End a session with a handoff section: git revision, register summary, blockers that
need a human, and the next commands.

## 8. Self-review

- Did I use any data source not in the registry?
- Did I hide missingness, or interpolate pose across a gap?
- Did I change a metric without versioning it, or touch a pre-registered criterion?
- Did I introduce target leakage?
- Can every new UI value be explained, with its lineage label?
- Did I add a magic number that is not in config or in a versioned parameter set?
- Did I commit data, secrets or prohibited assets?
- Do the docs, the register and the record say the same thing as the code?

## 9. Report

```text
Summary:
Files changed:
Source/competition impact:
Data/schema contracts affected:
Metric/experiment impact (versions, ADR or experiment created):
Tests executed and results (and what was not run):
Assumptions introduced:
Unresolved risks/limitations:
```

## 10. Git

The full policy is in `docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md`. In short:

- Work on a feature branch. Use one coherent, validated change per commit. The subject
  is imperative and at most 72 characters; the body states what, why and the evidence.
- Do not push to `main`. Do not rewrite history that others may have pulled.
- Open a pull request only when asked, against the branch this work builds on
  (stacked PRs), and fill in `.github/pull_request_template.md`. CI must be green
  before review.
- Merge with a merge commit, never squash or rebase: experiment records cite commit
  hashes.
