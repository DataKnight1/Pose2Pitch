# Git and Release Workflow

## Main branch policy

`main` should remain reproducible and passing. Use short-lived feature or experiment
branches (naming: spec 12). Agents never push to `main` directly. Changes reach it
through a reviewed pull request with green CI.

## Pull request requirements

- linked issue/task;
- concise scope;
- tests;
- docs;
- source/compliance note;
- metric version/experiment/ADR when applicable.

## Checks (as built)

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main`,
without competition data:

| Job | Check |
|---|---|
| `checks` | `tools/repo_hygiene.py`: data-file, size and secret scan of the tree |
| `checks` | `tools/release_check.py`: full-history secret and large-file scan, licence, pinned requirements |
| `checks` | `ruff check .`: Python lint |
| `checks` | `tools/task_register.py check`: register consistency and evidence paths |
| `checks` | `tools/check_docs.py`: Markdown links, quoted paths, docs structure |
| `checks` | `pytest -q`: unit, contract, integration and scientific tests (browser tests skip without Playwright) |
| `browser` | Playwright browser tests (pose viewer, 3D match, playback, workspace, insight-first UI) |

`.github/workflows/full-data.yml` (manual) downloads the permitted data at the
pinned revision, then verifies checksums, builds and validates the store, and runs
the audits. There is no type-check, web lint or web build job (ADR-0006).

## Raw-data protection

CI/pre-commit should reject:

- known raw data path patterns;
- archives/JSONL/Parquet above defined size unless explicitly allowlisted synthetic fixture;
- filenames matching SkillCorner full-match raw files;
- secrets/tokens.

## Releases

Use semantic project releases, e.g.:

```text
v0.1.0  pipeline prototype
v0.2.0  pose analytics
v0.3.0  DRS + experiments
v0.4.0  dashboard beta
v1.0.0  competition submission
```

A release tag records code state; analytical metric versions remain independent.

## Competition freeze

At final freeze:

1. stop feature work;
2. run full clean-room reproduction;
3. verify competition rules again;
4. freeze data/config hashes;
5. generate headline artifacts;
6. audit README word/figure limits;
7. tag release;
8. archive release manifest.

## Changelog

Until the first tagged release, `delivery/EXECUTION_RECORD.md` is the change history
(per task and session, with evidence). Create `CHANGELOG.md` with the first release
tag, and keep these sections separate:

- Added;
- Changed;
- Fixed;
- Analytical changes;
- Reproducibility changes.

A change to DRS semantics must appear under Analytical changes.
