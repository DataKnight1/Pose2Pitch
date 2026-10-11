# Contributing

Thank you for contributing to Pose2Pitch (research engine: Defensive Twin).

## Before starting

Read [`AGENTS.md`](AGENTS.md). It holds the rules for humans and coding agents alike:
competition data boundary, scientific integrity, engineering and the definition of
done. Then follow the [agent workflow](docs/development/AGENT_WORKFLOW.md) and find
the relevant documents in the [documentation index](docs/README.md). The
[project wiki](https://github.com/DataKnight1/Pose2Pitch/wiki) is a shorter guide; its
source is [`wiki/`](wiki/Home.md), and changes to it go through pull requests like any
other file.

## Issues

Open an issue with one of the forms: **Bug report**, **Task** (linked to an id in
`delivery/tasks.json`) or **Experiment proposal**. Open one before material analytical
or architectural changes. Report security problems privately ([`SECURITY.md`](SECURITY.md)).

## Branches, commits and pull requests

The full policy is [spec 25](docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md). In short:

- Work on a branch; never push to `main`. Keep a PR small enough to review, and fill in
  the pull request template.
- Commit subjects are imperative, at most 72 characters, and carry no `fixup!` or `WIP`
  commits by the time of review (`python tools/check_commits.py`).
- Pull requests are merged with a merge commit after CI is green, because experiment
  records cite commit hashes. Never rewrite shared history.
- Include tests, and update the specifications in the same change when semantics
  change. A metric change needs a new metric version, plus an experiment or an ADR.
- Reference the task id from `delivery/tasks.json` and update the task register,
  `delivery/EXECUTION_RECORD.md` and, for user-visible changes, `CHANGELOG.md`.

## Quality gates

Run the gates listed in the workflow before asking for review; CI runs the same ones:

```bash
python -m pytest -q
python -m ruff format --check . && python -m ruff check .
python tools/js_style.py
python tools/check_docs.py
python tools/task_register.py check
python tools/check_commits.py
```

## Data policy

- Do not commit SkillCorner raw data, processed stores, or external football data or
  assets.
- Synthetic test fixtures must be minimal and must not reveal restricted or private
  data.

## Analytical integrity

- Keep negative experiment results and never edit a pre-registration after results
  exist.
- Disclose assumptions and avoid target leakage.
- Do not present heuristic metrics as validated facts.
