# Development workflow

## Rules first

[AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md) is the single
contract for humans and coding agents: the competition data boundary, data and
analytics rules, scientific integrity, engineering, naming and the definition of done.
The execution procedure is the
[agent workflow](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/development/AGENT_WORKFLOW.md).

## Where work is tracked

| Place | Holds |
|---|---|
| [Issues](https://github.com/DataKnight1/Pose2Pitch/issues) | Open work, bugs, decisions and human reviews; each names its task id |
| [Task register](https://github.com/DataKnight1/Pose2Pitch/blob/main/delivery/tasks.json) | Every task's status, dependencies and evidence paths (`python tools/task_register.py board`) |
| [Execution record](https://github.com/DataKnight1/Pose2Pitch/blob/main/delivery/EXECUTION_RECORD.md) | What was done, the commands run and their results |
| Pull requests | The change itself, its verification and its scientific impact |

Status vocabulary: not_started → ready → in_progress → implementation_complete →
tested → scientifically_validated → human_review_required → fully_accepted (plus
blocked). `tested` means the checks pass; it never implies scientific validity.

## Quality gates

Run before every commit that changes code, data contracts or documentation:

```bash
pytest -q                                  # unit, contract, integration, scientific, browser
ruff format --check . && ruff check .      # formatting, lint, docstrings, type annotations
python tools/js_style.py                   # JavaScript descriptions, 120-column code lines
python tools/task_register.py check        # statuses, dependencies, evidence paths
python tools/check_docs.py                 # links (wiki included), paths, docs structure
python tools/repo_hygiene.py               # no data, large files or secrets
python tools/release_check.py --competition-readme README.md
```

Code standards ([spec 13](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/13_ENGINEERING_STANDARDS.md)):
every Python module, class and function has a docstring and type annotations; every
JavaScript function has a description; lines stay within 120 columns.

## Branches, commits and pull requests

The policy is [spec 25](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md):

- Work on a branch; never push to `main`.
- One branch, one pull request, opened against the branch it builds on.
- Fill in the pull request template: tasks, scientific and data impact, verification.
- Commit subjects are imperative and at most 72 characters (CI checks this).
- CI must be green before review and before merge.
- **Merge with a merge commit, never squash or rebase:** experiment records cite commit
  hashes, which a squash would orphan.

## Experiments

A confirmatory experiment commits its hypotheses, eligibility rules and success
criteria before results exist, runs on a clean commit with the full pose archives, and
is never edited afterwards; a correction is a new version. Propose one with the
[experiment issue form](https://github.com/DataKnight1/Pose2Pitch/issues/new/choose).
See [spec 10](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/10_EXPERIMENTATION.md).
