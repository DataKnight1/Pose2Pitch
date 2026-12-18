# Getting started

This page takes you from a clean checkout to a running app. Three routes exist, from quickest to most complete:

| Route | Data needed | What you get |
|---|---|---|
| [Offline static viewer](#offline-static-viewer) | none | A synthetic match with invented teams, in one HTML file |
| [Sample data](#sample-data) | about 200 MB (tracking, events and a 2 MB pose sample) | The real app on a **partial** store built from the official one-phase pose sample |
| [Full data](#full-data) | about 1.3 GB of pose archives | The real app on both complete matches; the only route that reproduces the findings |

## Requirements

- Python **3.11 or newer** (the pinned NumPy 2.3 needs it).
- About 3 GB of free disk for the full data (the pose archives are 1.3 GB and the processed store is larger).
- Network access to GitHub and Hugging Face for the first download, or local copies of the pose archives (see [Pose archives you already have](#pose-archives-you-already-have)).

No Node.js, no build step and no external service are needed. The frontend is static ES modules served by the Python server.

## Install

Run every command from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate        # macOS and Linux
# .venv\Scripts\Activate.ps1     # Windows PowerShell
# .venv\Scripts\activate.bat     # Windows Command Prompt
python -m pip install -r requirements.txt
```

Every requirement is pinned with `==`. Tests and linting need `requirements-dev.txt` as well (see [development](development.md)).

## Sample data

The official sample covers one phase of play of one match. It is enough to explore the interface, but every view labels the store as partial, and it does **not** reproduce the research findings.

```bash
python scripts/pipeline/download_data.py --no-pose --pose-sample
python scripts/pipeline/process_data.py --pose-source sample
python -m pose2pitch --open
```

`--no-pose` skips the large Hugging Face archives. `--pose-sample` fetches the small official sample. The server starts at `http://127.0.0.1:8000`; add `--port 8001` to change the port, or omit `--open` to keep the browser closed. `python -m pose2pitch.api.server` is the same command.

## Full data

```bash
python scripts/pipeline/download_data.py --pose-sample
python scripts/pipeline/process_data.py
python scripts/pipeline/materialize_features.py
python scripts/pipeline/validate_data.py
python -m pose2pitch --open
```

| Step | What it does |
|---|---|
| `download_data.py` | Fetches tracking, events, phases of play and both full pose archives at the pinned revision, and verifies every file by hash. Verified files are reused; a file that fails is quarantined. |
| `process_data.py` | Builds `data/processed/defensive_twin.duckdb` with full-resolution pose. This is the slow step. |
| `materialize_features.py` | Builds the versioned derived tables (event windows, kinematics, pose features) with their lineage catalogue. |
| `validate_data.py` | Strict check of the store. It must end with `[OK] Defensive Twin data validation passed`. |
| `python -m pose2pitch` | Serves the API and the web app. |

Re-running is incremental: verified downloads are reused, matches already in the store are skipped, and a match stored by an older pipeline version is rebuilt.

`python scripts/pipeline/bootstrap.py` chains download, process and materialise in one command (`--download`, `--process` and `--materialize` select single stages).

### Pose archives you already have

If you downloaded the two pose archives yourself, point the downloader at them. A copy is accepted only if its size and SHA-256 match the pinned upstream manifest.

```bash
python scripts/pipeline/download_data.py --pose-sample \
  --pose-from 1925299=/path/to/1925299.jsonl.zip \
  --pose-from 1996435=/path/to/1996435.jsonl.zip
```

### A partial store

`process_data.py --pose-source sample` builds a store from the pose sample only. Strict validation fails on such a store unless you pass `--allow-partial-pose` to `validate_data.py`, in which case it reports a warning and keeps the store labelled partial.

## Windows: one click

Double-click `RUN_DEFENSIVE_TWIN.bat`. It runs six steps:

1. creates `.venv` (it checks for Python 3.11 or newer);
2. installs the pinned dependencies;
3. downloads and verifies the official SkillCorner data;
4. processes it into the local DuckDB store;
5. builds the derived tables;
6. starts the app and opens `http://127.0.0.1:8000`.

Close the terminal or press Ctrl+C to stop the app. If a step fails, the window says so and points to the setup log. Re-running resumes: existing downloads are retained.

After a successful setup the launcher records what it used (requirements, settings, code, Python version, local photos and logos, and the processed store). A later launch with nothing changed skips steps 2 to 5 and starts the app at once. Any change runs the full setup again; `RUN_DEFENSIVE_TWIN.bat setup` forces it.

## Offline static viewer

The static viewer is the same interface built into one self-contained `index.html` that plays a **synthetic** match (invented teams, movements and poses). It needs no server, network or data.

```bash
python scripts/portal/build_portal.py
```

Open `portal-dist/index.html` in a recent browser (it needs gzip decompression, import maps and Web Crypto). Keep the licence notice file next to it when you share the viewer.

You can also download the same file from a CI run: open **Actions**, choose the latest successful **Pose2Pitch portal** run and download the **Pose2Pitch-viewer** artifact. The public demo is [https://dataknight1.github.io/Pose2Pitch/](https://dataknight1.github.io/Pose2Pitch/).

The viewer offers **Play simulated match**, **Models & evidence** and **Open match package**. A match package is a local `.p2p` file exported from a processed store with `scripts/portal/export_portal.py`. A package holds unencrypted match data: keep it on trusted storage and never add it to Git or a public site. The viewer reads packages locally and keeps no copy after a reload.

## Optional local club badges

The app shows neutral badges by default. If you have the right to use club logos or player photos, put them in `Club Logos/` and `Players/` and run `python scripts/pipeline/prepare_assets.py`. It maps them into the gitignored `web/assets/teams/`. These images are display-only: they never enter features, models or outputs, and they must not be committed.

## Next steps

- [User guide](user-guide.md): a tour of every view.
- [Troubleshooting](troubleshooting.md): download, store and browser problems.
- [Research](research.md): how to regenerate the experiment records.
