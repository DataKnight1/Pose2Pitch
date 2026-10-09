# Git and Release Workflow

## Main branch policy

`main` should remain reproducible and passing. Use short-lived feature/experiment branches.

## Pull request requirements

- linked issue/task;
- concise scope;
- tests;
- docs;
- source/compliance note;
- metric version/experiment/ADR when applicable.

## Recommended checks

```text
lint-python
typecheck-python
test-unit
test-contract
test-integration
lint-web
test-web
build-web
secret-scan
data-file-scan
markdown-link-check
```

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

Maintain `CHANGELOG.md` once implementation begins. Separate:

- Added;
- Changed;
- Fixed;
- Analytical changes;
- Reproducibility changes.

A change to DRS semantics must appear under Analytical changes.
