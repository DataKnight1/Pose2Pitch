# Reproducibility Specification

## Goal

For the static demonstration and local match export, follow the
[portal build and verification instructions](35_STATIC_PORTAL.md).

A technically competent reviewer can do the following without proprietary software:

- clone the public repository;
- obtain the official allowed data;
- run the documented commands;
- recreate the headline tables, the experiment results and the dashboard.

## Environment

Committed:

- `requirements.txt` (runtime) and `requirements-dev.txt` (Playwright, ruff), every
  line pinned with `==` and checked by `tools/release_check.py`;
- `ruff.toml`;
- `config/settings.json`, with the pinned upstream SkillCorner revision.

Python 3.11 or newer is required; CI uses 3.13. There is no frontend toolchain, and
the browser loads vendored ES modules (ADR-0006). No environment variables or secrets
are needed. The originally planned `uv.lock`, `pyproject.toml`, `.python-version`,
`pnpm` lockfile and `.env.example` were not adopted (ADR-0006).

## Data reproducibility

Competition data is never committed. Instead:

- `scripts/download_data.py` fetches every file at the pinned revision and verifies
  it against an independent reference: the LFS oid for tracking, the upstream
  `MANIFEST.json` for pose, git blob ids for small files;
- a file that fails verification is quarantined, not replaced;
- expected filenames and match IDs are fixed by `config/settings.json` and spec 07;
- hashes are recorded in `data/raw/<match>/download_manifest.json` and in the
  store's `source_files` table. An evidence run (`scripts/run_pose_evidence.py`) also
  rewrites the committed `artifacts/manifests/data_inventory.json` (`--inventory`); everyday
  downloads and the launcher leave it alone.

## Determinism

Every experiment run records its random seeds, package versions, Git commit and
dirty flag, data hashes, config hash and the versions it used (spec 11). Algorithms
are deterministic. Bootstrap and sampling use fixed seeds (for example `20261010`).
Evidence runs refuse a dirty worktree or a partial-pose store.

## Clean-room command sequence

```bash
git clone https://github.com/DataKnight1/Pose2Pitch && cd Pose2Pitch
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium               # browser tests only

python -m pytest -q                                  # no competition data needed

python scripts/download_data.py --pose-sample        # verified acquisition (needs Hugging Face for full pose)
python scripts/process_data.py                       # full pose; --pose-source sample for a labelled partial store
python scripts/materialize_features.py
python scripts/validate_data.py
python -m app.server --open                          # http://127.0.0.1:8000
```

To reproduce the evidence, use the single gated command
`python scripts/run_pose_evidence.py`. It runs these steps in order and stops at the
first failure: verify downloads, full ingest, strict validation, retention audit,
materialization, the pre-registered experiments, reports and release checks. It
refuses a dirty worktree. Each experiment README names its own command as well.

On Windows, `RUN_DEFENSIVE_TWIN.bat` runs the setup, download, processing and server
steps in one go. A later launch skips the setup while its stamp
(`data/processed/launch_ready.json`, written by `scripts/launch_ready.py`) still matches the
requirements, settings, code, local assets and store. `RUN_DEFENSIVE_TWIN.bat setup`
forces the full sequence, which is the one to use for reproduction.

## Reproduction manifest

Every headline result traces to an experiment record with:

```json
{
  "git_commit": "…", "dirty_worktree": false,
  "experiment_id": "exp_YYYYMMDD_slug_vNN",
  "params": "params.json (config_sha256 in run.json)",
  "match_ids": [1925299, 1996435],
  "data_manifest": "data_manifest.json (SHA-256 per input file)",
  "environment": "environment.json"
}
```

## README restriction strategy

The competition README has a word and figure limit. Keep detailed methodology in
`docs/` and link to it. The competition README contains only:

- question;
- method;
- main finding;
- two strongest visuals/tables maximum;
- setup/reproduction commands;
- limitations;
- links to detailed docs.
