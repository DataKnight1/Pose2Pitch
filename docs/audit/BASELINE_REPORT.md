# Baseline Report (P0-02)

- Date: 2026-10-10
- Revision: `de950bc3772b4fd5539d18d28baf2bf7b377dfe4` (branch `claude/keen-davinci-oxjxyb`, identical to `main`)
- Host: Linux container, Python 3.13.16
- Environment: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`

## 1. Test suite

### 1a. As specified (`requirements.txt` only)

```text
$ .venv/bin/python -m pytest -q
....sss.............ss..............sssss...Fs
1 failed, 34 passed, 12 skipped in 1.73s
```

All 12 skips: `could not import 'playwright.sync_api'`. Playwright is not in
`requirements.txt`, so the browser tests are silently skipped in a clean setup.

### 1b. With Playwright matching the pre-installed Chromium build (1194)

`playwright==1.63.0` (latest) looked for `chromium_headless_shell-1243` and failed.
`playwright==1.56.0` matches the installed build:

```text
$ PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 .venv/bin/pip install "playwright==1.56.0"
$ .venv/bin/python -m pytest -q
...................................................F.
1 failed, 52 passed in 19.75s
```

### 1c. The failure

```text
FAILED tests/test_static_contract.py::test_optional_assets_are_present_as_directories
AssertionError: assert False  (web/assets/teams/1802/players is not a directory)
```

Root cause: `.gitignore` whitelists `web/assets/teams/*/players/.gitkeep`, but the
placeholder files were never committed, so the directories do not exist in a fresh
clone (defect D6). This is a real reproducibility failure, not a flaky test.

## 2. Application initialization

```text
routes: /, /api/health, /api/matches, /api/matches/{id}/context, /meta,
        /performance-review, /players/{pid}/snapshot, /players/{pid}/timeline,
        /reader-files, /reader-files/{kind}, /segment (+ /docs, /openapi.json)
GET /api/health   -> 200 {"database_exists": false, "database": "defensive_twin.duckdb", ...}
GET /api/matches  -> 503 "Processed database not found ..."
GET /             -> 200
```

Findings: the health endpoint discloses an absolute filesystem path; endpoints other
than `/matches`, `/meta`, `/segment`, `/snapshot`, `/performance-review` (e.g.
`/context`, `/timeline`) raise an unhandled 500 when the database is missing.

## 3. Data validation

```text
$ .venv/bin/python scripts/validate_data.py
[FAIL] Database does not exist: .../data/processed/defensive_twin.duckdb
exit=1
```

No processed store ships with the repository (correct: data is gitignored). Building
one requires the body-pose archives, which `scripts/process_data.py` treats as
mandatory for every match.

## 4. Runtime prerequisites

| Prerequisite | State |
|---|---|
| GitHub raw (`raw.githubusercontent.com`) | reachable |
| GitHub LFS media (`media.githubusercontent.com`) | reachable; tracking verified against LFS oid |
| GitHub REST API (`api.github.com`) | 403 via proxy (not needed) |
| Hugging Face (`huggingface.co`) | **denied by environment egress policy** |
| Full body-pose archives | **unavailable** → full-match pose experiments blocked |
| Official pose sample | available (309 frames, one phase) |
| Chromium | pre-installed build 1194 |
| Node/npm | not used (constraint) |

## 5. Commands used for the source audit

All facts in `SKILLCORNER_DATA_AUDIT.md` were produced with ad-hoc DuckDB / Python
scripts over the raw files. The reproducible equivalents are now
`scripts/audit_sources.py` (P1) and the experiment scripts under
`experiments/`; see `docs/audit/EXECUTION_RECORD.md`.
