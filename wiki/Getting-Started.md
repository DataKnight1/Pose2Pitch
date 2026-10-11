# Getting started

## What you need

- Python **3.11 or newer** (NumPy 2.3 requires it).
- About 3 GB of free disk: the pose archives are 1.3 GB and the processed store is larger.
- Network access to GitHub and Hugging Face for the first download (or local copies of
  the pose archives, see below).

No Node.js, no build step and no external service are needed.

## Windows: one click

Double-click `RUN_DEFENSIVE_TWIN.bat`. It runs six steps:

1. creates `.venv` (it checks for Python 3.11+);
2. installs the pinned dependencies;
3. downloads and verifies the official SkillCorner data;
4. processes it into the local DuckDB store;
5. builds the derived tables that Insights and Match Studio use;
6. starts the app and opens http://127.0.0.1:8000.

Re-running is incremental: verified files are reused, current matches are skipped, and
a match stored by an older pipeline is rebuilt automatically.

## Any operating system: step by step

```bash
python -m venv .venv
. .venv/bin/activate                      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python scripts/download_data.py --pose-sample
python scripts/process_data.py
python scripts/materialize_features.py
python scripts/validate_data.py
python -m app.server --open
```

| Step | What it does |
|---|---|
| `download_data.py` | Fetches tracking, events, phases and the two full pose archives at the pinned revision and verifies each file by hash. Verified files are reused; a file that fails is quarantined. |
| `process_data.py` | Builds `data/processed/defensive_twin.duckdb` with full-resolution pose. The slow step. |
| `materialize_features.py` | Builds the versioned derived tables (event windows, kinematics, pose features) with lineage. |
| `validate_data.py` | Strict check of the store. It must end with `[OK] Defensive Twin data validation passed`. |
| `app.server` | Serves the API and the web app on http://127.0.0.1:8000 (`--port` to change). |

### Pose archives you already have

If you downloaded the two pose archives yourself, point the downloader at them. They
are accepted only if their size and SHA-256 match the pinned upstream manifest:

```bash
python scripts/download_data.py --pose-sample \
  --pose-from 1925299=/path/to/1925299_bodypose.jsonl.zip \
  --pose-from 1996435=/path/to/1996435_bodypose.jsonl.zip
```

### Without the full pose archives

`python scripts/process_data.py --pose-source sample` builds a store from the official
one-phase pose sample. It is labelled partial everywhere, and strict validation fails
unless you pass `--allow-partial-pose`.

## Reproduce the evidence

`python scripts/run_pose_evidence.py` runs the whole chain in order (download, build,
validate, pose retention audit, derived tables, the three pre-registered experiments,
reports) and stops at the first failure. It rewrites the experiment records:
`git diff experiments/` should show only run metadata changing, and
`git checkout -- experiments/` restores the committed records.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

Next: [Using the app](Using-the-App). Problems: [Troubleshooting](Troubleshooting).
