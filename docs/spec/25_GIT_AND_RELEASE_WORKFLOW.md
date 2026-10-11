# Git and Release Workflow

## Main branch policy

`main` should remain reproducible and passing. Use short-lived feature or experiment
branches (naming: spec 12). Nobody pushes to `main` directly, agents included. Changes
reach it only through a reviewed pull request with green CI.

## Pull request policy

1. **One branch, one pull request.** A branch that builds on another unmerged branch
   opens its pull request against that branch (a stacked PR), so CI and review cover
   exactly its own commits. Retarget it to `main` once its base has merged.
2. **The template is the description.** `.github/pull_request_template.md` asks for
   the summary, the task ids from `delivery/tasks.json`, the scientific and data
   impact (metric versions, experiments, pre-registered criteria, contracts, ADRs),
   the verification commands with their results, and the AGENTS.md section 8
   checklist. Write "none" rather than deleting a section.
3. **CI is green on the latest commit** (`checks` and `browser` jobs) before review is
   requested and again before merge. A red check is fixed in the PR. It is never
   skipped, disabled or rerun until it passes by chance.
4. **Review.** `.github/CODEOWNERS` requests the maintainer on every pull request.
   A PR that changes a pre-registration, a metric definition, the competition
   boundary or a task to `fully_accepted` needs explicit human approval.
5. **Merge with a merge commit.** Do not squash or rebase-merge. Experiment records
   (`experiments/<id>/run.json`, derived-table lineage, reports) cite exact commit
   hashes as evidence. Squashing would leave those commits unreachable from `main`
   and break the evidence chain.
6. **Superseded pull requests** are closed with a comment that links the PR that
   carries their commits. The maintainer closes them; an agent never does.

## Commit messages

- Subject: imperative, at most 72 characters, optionally prefixed with the area or
  task (`P5-05: bound Insights curation …`, `CI: …`, `Docs: …`, `Style: …`).
- Body: what changed and why, and the evidence (commands, counts, experiment ids),
  wrapped at 72 to 100 columns. Trivial commits may omit it.
- One coherent, validated change per commit. Formatting-only commits are kept separate
  and listed in `.git-blame-ignore-revs`.
- Agent commits end with their `Co-Authored-By:` trailer. Model identifiers never
  appear in commit messages, PRs or code.
- Pushed history is never rewritten (no force push, amend or rebase of shared
  commits). A mistake is corrected by a new commit.

## Branch protection (repository settings)

These GitHub settings are not stored in the repository; the maintainer sets them
under *Settings → Branches* and *Settings → General → Pull Requests*:

- protect `main`: require a pull request before merging, require the `checks` and
  `browser` status checks to pass with the branch up to date, require conversation
  resolution, and block force pushes and deletion;
- allow merge commits only (disable squash and rebase merging, see rule 5);
- optionally require review from code owners.

## Checks (as built)

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main`,
without competition data:

| Job | Check |
|---|---|
| `checks` | `tools/repo_hygiene.py`: data-file, size and secret scan of the tree |
| `checks` | `tools/release_check.py --competition-readme README.md`: full-history secret and large-file scan, licence, pinned requirements, competition README limits (≤ 1000 words, ≤ 2 figures/tables) |
| `checks` | `ruff format --check .`: Python formatting (120 columns) |
| `checks` | `ruff check .`: pyflakes, line length, docstrings (D), type annotations (ANN) |
| `checks` | `tools/task_register.py check`: register consistency and evidence paths |
| `checks` | `tools/check_docs.py`: Markdown links, quoted paths, docs structure |
| `checks` | `pytest -q`: unit, contract, integration and scientific tests (browser tests skip without Playwright) |
| `browser` | Playwright browser tests (pose viewer, 3D match, playback, workspace, insight-first UI) |

`.github/workflows/full-data.yml` (manual) downloads the permitted data at the
pinned revision, then verifies checksums, builds and validates the store, and runs
the audits. There is no type-check or web build job (ADR-0006). JavaScript is checked
by `tests/test_code_documentation.py` (descriptions, line length), not by a Node linter.
A newer push to the same branch cancels the superseded CI run.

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
