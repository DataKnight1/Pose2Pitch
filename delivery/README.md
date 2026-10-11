# Delivery

The live backlog and its evidence, part of the authoritative hierarchy in
[`AGENTS.md`](../AGENTS.md):

| File | Role |
|---|---|
| [`tasks.json`](tasks.json) | the live task register: id, phase, dependencies, status, evidence paths, note |
| [`EXECUTION_RECORD.md`](EXECUTION_RECORD.md) | progress and evidence, one entry per task or session, with handoffs |
| [`../tools/task_register.py`](../tools/task_register.py) | validation and views |

```bash
python tools/task_register.py check     # statuses, dependencies, cycles, evidence paths, record coverage
python tools/task_register.py board     # one line per task
python tools/task_register.py ready     # tasks whose dependencies are done
```

The procedure for picking up a task, the status vocabulary and the execution-record
format are in
[`docs/development/AGENT_WORKFLOW.md`](../docs/development/AGENT_WORKFLOW.md).
`tested` means software tests pass; it never implies scientific validity.

## Current state (2026-10-11)

- 41 tasks: 37 `tested`, 1 `scientifically_validated` (P2-02, internal validation on
  two matches), 2 `human_review_required` and 1 `fully_accepted`.
- **P3-06** is `fully_accepted`: the owner approved its interpretation on 2026-10-11
  (a predictive late cue for the pass target, not evidence of awareness or perception;
  issue #7).
- The `human_review_required` tasks, each tracked as a GitHub issue:
  - **P5-04:** a task-based evaluation with unfamiliar analysts
    ([protocol](../docs/product/HUMAN_EVALUATION.md); issue #8).
  - **P8-01:** the README wording and the region (USA) are approved; the pitch video,
    the licence review sign-off, the rules re-check and the release tag remain
    ([release readiness](../docs/release/RELEASE_READINESS.md); issue #6).

## Open constraints

| Constraint | Affects | Needed |
|---|---|---|
| Hugging Face hosts are refused by some cloud egress policies | rebuilding the full-pose store in such an environment | allow `huggingface.co` (with its LFS/Xet hosts), or supply verified copies with `scripts/download_data.py --pose-from MATCH=PATH_OR_URL`. On 2026-10-10 the owner widened network access and both archives were downloaded, verified and ingested |
| No expert labels and no gaze ground truth | perceptual validity of visual access (P3-06) | out of scope under the competition rules; must be stated as unverified |

## Provenance of the register (P0-04)

The execution protocol for this project referred to an external "Agent Delivery Kit":
an orchestrator script, a tasks board, an agents folder and a specs folder. On
2026-10-10 it was searched for in the working tree, on every remote branch and across
the execution environment, and **it did not exist**. No status was imported from it.
Following the protocol's fallback rule, `delivery/tasks.json` became the single
reconciled backlog and `tools/task_register.py` its validator.

The original September roadmap (spec 17) is archived with a phase-to-task
reconciliation in [`docs/archive/17_ROADMAP.md`](../docs/archive/17_ROADMAP.md).
