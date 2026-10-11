# CI/CD

All workflows are in `.github/workflows/`. None downloads competition data except the
manual full-data workflow.

| Workflow | Runs on | What it does |
|---|---|---|
| `ci` → `checks` | every pull request, pushes to `main`, releases | repository hygiene, release checks (full history, licence, pins, competition README limits), commit messages (pull requests), ruff format and lint, task register, documentation and wiki links, the full test suite |
| `ci` → `browser` | after `checks` | Playwright browser tests: pose renderer, playback, workspace, insight-first UI |
| `codeql` | pull requests, pushes to `main`, weekly | GitHub CodeQL security analysis of the Python and JavaScript code (vendored files excluded); skipped with a notice while the repository is private |
| `release` | a pushed tag `vX.Y.Z` | reruns `ci` on the tagged commit, checks the tag is on `main`, publishes a GitHub release with the matching CHANGELOG section |
| `wiki` | pushes to `main` that change `wiki/` | publishes `wiki/` to this wiki (needs a public repository on GitHub Free) |
| `full-data-verification` | manual | downloads the data at the pinned revision, builds and validates the store, runs the audits |

[Dependabot](https://github.com/DataKnight1/Pose2Pitch/blob/main/.github/dependabot.yml)
proposes monthly GitHub Actions updates. Python version updates are off on purpose:
requirements are pinned and recorded in every experiment run, so only security updates
are proposed.

## Required checks

Protect `main` (Settings → Rules → Rulesets): require a pull request, require the
`checks` and `browser` status checks with the branch up to date, require conversation
resolution, block force pushes and deletion, and allow merge commits only. With a single
maintainer, set required approvals to 0: GitHub does not let an author approve their
own pull request.

## Cutting a release

1. Move the `Unreleased` entries of `CHANGELOG.md` under `## [vX.Y.Z] - YYYY-MM-DD` in a
   pull request, and merge it.
2. Tag the merge commit on `main` and push the tag:

   ```bash
   git switch main && git pull
   git tag -a vX.Y.Z -m "Pose2Pitch vX.Y.Z"
   git push origin vX.Y.Z
   ```

3. The `release` workflow reruns every check and publishes the release; a tag without
   a changelog section fails it.

A release tag records the code state; analytical metric versions stay independent.
