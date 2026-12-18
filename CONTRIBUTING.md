# Contributing

Thank you for contributing to Pose2Pitch (research engine: Defensive Twin).

## Before starting

Read [`AGENTS.md`](AGENTS.md). It holds the rules for humans and coding agents alike:
competition data boundary, scientific integrity, engineering and the definition of
done. Then find the relevant pages in the [documentation index](docs/README.md);
[development](docs/development.md) describes the repository layout, the tests and CI.

## Issues

Open an issue with the **Bug report** form, or a blank issue for a proposal. Open one
before material analytical or architectural changes. Report security problems privately ([`SECURITY.md`](SECURITY.md)).

## Branches, commits and pull requests

- Work on a branch; never push to `main`. Keep a PR small enough to review, and fill in
  the pull request template.
- Commit subjects are imperative, at most 72 characters, and carry no `fixup!` or `WIP`
  commits by the time of review (`python tools/check_commits.py`).
- Pull requests are merged with a merge commit after CI is green, because experiment
  records cite commit hashes. Never rewrite shared history.
- Include tests, and update the documentation in the same change when semantics
  change. A metric change needs a new metric version and a new experiment version.
- Update `CHANGELOG.md` for user-visible changes.

## Quality gates

Run these before asking for review; CI runs the same ones:

```bash
python -m pytest -q
python -m ruff format --check . && python -m ruff check .
python tools/js_style.py
python tools/check_docs.py
python tools/repo_hygiene.py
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
