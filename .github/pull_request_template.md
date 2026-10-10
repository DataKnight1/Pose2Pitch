<!-- PR policy: docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md. Delete lines that do not apply. -->

## Summary

<!-- What changes and why, in a few sentences. -->

## Tasks

<!-- Task ids from delivery/tasks.json and their status after this PR, e.g. "P5-05: tested". -->

## Changes

-

## Scientific and data impact

<!-- Write "none" where nothing changes. -->

- Metric or model versions:
- Experiments (new record, rerun, erratum):
- Pre-registered hypotheses, criteria or outcomes: unchanged
- Data contracts, API responses or UI lineage:
- ADR:

## Verification

<!-- Exact commands and their results, and what was not run (and why). -->

```text
python -m pytest -q
ruff format --check . && ruff check .
python tools/task_register.py check
python tools/check_docs.py
```

## Checklist (AGENTS.md section 8)

- [ ] Uses only the configured SkillCorner competition data; no raw data, pose archives, stores, secrets or prohibited assets committed
- [ ] Missing pose stays missing; pose uncertainty and facing ambiguity are handled as specified
- [ ] Specs, tests and docs change together with any contract, API or metric change
- [ ] `delivery/tasks.json` and `delivery/EXECUTION_RECORD.md` updated
- [ ] Claims do not exceed the evidence (`docs/spec/27_ANALYTICAL_REPORTING.md`)
- [ ] CI is green on the latest commit
