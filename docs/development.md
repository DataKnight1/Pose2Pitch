# Development

How the repository is laid out, how to test and lint it, what CI runs and how the public demo is deployed. For how the code is organised internally, see [architecture](architecture.md).

## Repository layout

| Path | Contents |
|---|---|
| `pose2pitch/` | The Python package: `data/`, `body/`, `space/`, `match/`, `twin/`, `research/`, `api/`, `portal/`, `config.py`, `cli.py` |
| `scripts/pipeline/` | Download, process, validate, materialise, audits, bootstrap, launch check, asset preparation |
| `scripts/research/` | `run_pose_evidence.py`, one runner per experiment, post hoc analyses, `build_reports.py` |
| `scripts/portal/` | `build_portal.py`, `export_portal.py`, `portal_simulation.py` |
| `scripts/checks/` | `verify_*.py` live browser checks of a running app on a processed store |
| `web/` | Static frontend: `index.html`, `css/`, `js/` (native ES modules, vendored three.js and icons), `portal/` (static viewer shell), `assets/` |
| `tests/` | The test suite and its synthetic fixtures |
| `tools/` | Quality gates used by CI |
| `config/settings.json` | Matches, pinned upstream revision, processing and research constants |
| `docs/` | This documentation |
| `data/`, `outputs/` | Gitignored: source and processed data, caches, and research outputs |
| `.github/` | Workflows, issue and pull request templates, CODEOWNERS, Dependabot and CodeQL configuration |

Requirements are pinned with `==`: `requirements.txt` for the application and tests, `requirements-dev.txt` for Playwright and ruff.

## Set up

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium    # only for the browser tests
```

## Tests

```bash
python -m pytest -q
```

The suite runs on synthetic fixtures that mirror the SkillCorner file formats. It downloads no data and needs no processed store. It covers pure analytics (geometry, facing, reachability, interception, visual access, body load, threat), data contracts and the pipeline, the API and its error model, experiment records and evaluation helpers, the static portal, and repository tooling.

**Browser tests** use Playwright and Chromium and cover the pose and 3D viewers, playback, the match page, the Defensive Twin, the workspace and the static portal. They skip when Playwright is not installed. Run a subset by file, for example:

```bash
python -m pytest -q tests/test_match_page_browser.py tests/test_portal_browser.py
```

**Live checks.** The `scripts/checks/verify_*.py` scripts drive a running server on a real processed store with Chromium, for example `python scripts/checks/verify_arena.py --url http://127.0.0.1:8000`. They write reports and screenshots under `outputs/ui/` (gitignored) and are for diagnosis on a full-data machine, not part of CI.

A test that replaces a third-party library uses its real signature. "Done" means the deliverable was tested as it ships: the real build or export, not only a mock.

## Lint, format and style

```bash
python -m ruff format --check .
python -m ruff check .
python tools/js_style.py
```

`ruff.toml` sets Python 3.11, a 120-column limit, Google-style docstrings and type annotations on every function signature (tests excepted). `tools/js_style.py` checks `web/js` without Node: every named function, class and method has a description comment, and code fits 120 columns.

## Quality tools

| Command | Checks |
|---|---|
| `python tools/repo_hygiene.py` | No source data, large data files, databases or secrets in Git |
| `python tools/release_check.py` | Repository hygiene, full Git history (no data-like or oversized blobs, no secret patterns), licence present, requirements pinned; `--competition-readme README.md` also checks the README limits (at most 1000 words including table cells and at most 2 figures and tables) |
| `python tools/check_docs.py` | Relative links and fragments resolve, backticked repository paths exist (generated folders such as `outputs/` and `data/` excepted), and every page under `docs/` is linked from the index |
| `python tools/check_commits.py` | Commit subjects are imperative, at most 72 characters, with no `fixup!`, `squash!` or `WIP`, and no workstation paths in any message |
| `python tools/js_style.py` | JavaScript documentation and line length |
| `python tools/release_notes.py vX.Y.Z` | Prints the matching `CHANGELOG.md` section for a release |

## Continuous integration

Workflows are in `.github/workflows/`. Third-party actions run with the minimum permissions they need.

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | push to `main`, pull requests | Repository hygiene, release check with the README limits, commit messages (pull requests), `ruff format --check`, `ruff check`, `check_docs.py`, then the full `pytest` run. A second job installs Playwright and Chromium on Ubuntu 24.04 and runs the browser tests |
| `codeql.yml` | push to `main`, pull requests, weekly | CodeQL analysis of Python and JavaScript. It is skipped with a notice while the repository is private |
| `full-data.yml` | manual | Downloads the permitted data at the pinned revision, verifies hashes, builds the store and runs the audits. The download is large and is not part of pull-request CI |
| `portal.yml` | push to `main` or `feat/**` touching the viewer, manual | Builds the synthetic static viewer from a clean checkout in a temporary database and uploads it as the **Pose2Pitch-viewer** artifact; on `main` it deploys to GitHub Pages |
| `release.yml` | tag `vX.Y.Z` | Reruns CI on the tagged commit (which must be on `main`), then publishes a GitHub release whose notes are the matching `CHANGELOG.md` section |

CI uses Python 3.13 and installs the pinned requirements. No competition data is downloaded: tests use synthetic fixtures.

## GitHub Pages

The public demo is built by `portal.yml` from `main`. It deploys only when the repository is public and Pages is enabled (**Settings, Pages, GitHub Actions**), and only `main` can deploy to the `github-pages` environment. The build runs the privacy checks and `tests/test_portal.py`, then `scripts/portal/build_portal.py`. The site contains only `index.html`, the licence notice and the service worker: the application, a synthetic match and aggregate research summaries. It never contains match data, processed databases, replay packages, caches or club artwork, and the workflow accepts no match package. To check the build locally, run `python -m pytest -q tests/test_portal.py tests/test_portal_browser.py`.

Anyone can still download the viewer from a workflow run (**Actions**, **Pose2Pitch portal**, **Pose2Pitch-viewer**) without Pages.

## Releases

Add a section for the version to `CHANGELOG.md`, merge through review, then tag the commit on `main`:

```bash
git tag -a vX.Y.Z -m "Pose2Pitch vX.Y.Z"
git push origin vX.Y.Z
```

## Contributing

Read the [contributing guide](../CONTRIBUTING.md) and the rules in [AGENTS.md](../AGENTS.md) before changing code, data contracts, metrics, visualisations or documentation. In short:

- Work on a branch and never push to `main`. Merge pull requests with a merge commit after CI is green, because experiment records cite commit hashes. Never rewrite shared history.
- Use only SkillCorner competition data; never commit raw or processed data, secrets, pose archives or databases.
- Add the open-source Python and static ES module stack only; add a dependency only when the standard library, NumPy or DuckDB cannot reasonably do the job, and pin it with `==`.
- Before changing a data contract, an API response or a metric definition, update the matching page in this documentation and add or change tests in the same change. A metric change needs a new version and a new experiment version.
- Never edit a pre-registration, a criterion or a recorded outcome after results exist. Keep negative results.
- Do not present a heuristic as validated. Use the strongest wording the evidence supports and no stronger.
- Report security issues privately, as described in the [security policy](../SECURITY.md).
