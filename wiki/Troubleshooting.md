# Troubleshooting

## Validation fails with "fabricated timestamp", "dynamic events without period" or "pose status 'unavailable'"

The store was built by an older version of the pipeline. Current versions detect this
and rebuild the match automatically the next time you run `process_data.py` (the log
says `was processed by an older pipeline ... rebuilding it`). To force a full rebuild:

```bash
python scripts/process_data.py --force
python scripts/materialize_features.py
python scripts/validate_data.py
```

## Match Studio says "derived tables not materialized"

Run `python scripts/materialize_features.py`, then restart the app. The Windows
launcher does this as its fifth step.

## `materialize_features.py`: "cannot open the store for writing"

Another process holds the store, usually the running app. Stop the server (Ctrl+C),
run the command again, then restart the server.

## `materialize_features.py`: "NOT NULL constraint failed: pose_features_25hz.source_observation"

The store predates pose observation identities. Rebuild it as in the first section.

## `materialize_features.py`: inputs changed for a stored version

A derived table was built from different inputs. Rebuild it explicitly with
`python scripts/materialize_features.py --replace`.

## Validation: "full verified archive not ingested"

The match was processed without the full pose archive (`--pose-source sample` or
`none`). Download the archives (see [Getting started](Getting-Started)) and run
`process_data.py` again; a match stored from a different pose source is rebuilt
automatically. `--allow-partial-pose` accepts a partial store on purpose, and reports it as a warning.

## The launcher stops at "Python 3.11 or newer is required"

Install Python 3.11+ from python.org. If an old `.venv` exists, delete the `.venv`
folder and run the launcher again.

## The pose download is slow or blocked

Download the two archives in a browser and pass them with `--pose-from` (see
[Getting started](Getting-Started)). They are verified against the pinned manifest.

## `git status` shows `artifacts/manifests/data_inventory.json` modified

The downloader rewrites the inventory with your local paths. Do not commit it:
`git checkout -- artifacts/manifests/data_inventory.json`.

## Port 8000 is in use

`python -m app.server --port 8010 --open`.

## A SkillCorner reader stays on "Loading"

Use the reader's Reload button. If it persists, check the browser console and open an
issue with the match id and the reader (tracking or events).

## "The workspace could not start: … does not provide an export named …"

After an update, the browser reused an older cached copy of one JavaScript module and
mixed it with newer ones. Reload while bypassing the cache: Ctrl+F5 or Ctrl+Shift+R
(Cmd+Shift+R on macOS). Current versions tell the browser to revalidate every file
(`Cache-Control: no-cache`), so an update no longer leaves stale modules behind.

Still stuck? [Open a bug report](https://github.com/DataKnight1/Pose2Pitch/issues/new/choose).
