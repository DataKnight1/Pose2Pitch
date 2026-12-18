# Troubleshooting

Find the symptom, then the cause and the fix. For setup see [getting started](getting-started.md); for the API's error codes see [the API reference](api.md#errors).

## Install and environment

| Symptom | Cause and fix |
|---|---|
| `pip install` fails on NumPy, or imports fail | The pinned NumPy 2.3 needs Python 3.11 or newer. Check `python --version`. Delete an old `.venv` and recreate it with a newer Python |
| `python -m pose2pitch` says there is no module `pose2pitch` | Run from the repository root with the virtual environment active |
| The Windows launcher says Python 3.11 was not found | Install Python 3.11 or newer from python.org and rerun `RUN_DEFENSIVE_TWIN.bat`. If `.venv` was made by an older Python, delete the folder first |
| `ruff` or `pytest` not found | Install `requirements-dev.txt` as well as `requirements.txt` |

## Downloading data

| Symptom | Cause and fix |
|---|---|
| A download stops or times out | The downloader resumes. Rerun the same command: verified files are reused and only the missing ones are fetched |
| A file is reported as quarantined, or a hash does not match | The file does not equal the pinned upstream object (a partial download, or a Git-LFS pointer instead of the data). Delete it and rerun. Never edit files in `data/raw/` |
| Hugging Face is unreachable or answers 403 | The full pose archives come from Hugging Face. On a restricted network, download the two archives elsewhere and pass them with `--pose-from MATCH=PATH`; they are accepted only if size and SHA-256 match the manifest. Otherwise use the official pose sample |
| No network at all | `download_data.py --offline` verifies local files only and never uses the network |
| Not enough disk space | The full data needs about 3 GB. Free space or move the repository |

## Processing and the store

| Symptom | Cause and fix |
|---|---|
| `validate_data.py` fails with partial pose | The store was built from the pose sample. This is expected. Either build with the full archives, or run `validate_data.py --allow-partial-pose` to accept a store that stays labelled partial. Findings are not reproduced from a partial store |
| Processing is slow or runs out of memory | Full-resolution pose is large. Close other programs and rerun; processing is one transaction per match, so a failed match leaves no half-written rows. `process_data.py --force` rebuilds from scratch |
| A match stored by an older pipeline version | Rerun `process_data.py` then `materialize_features.py`; stale matches are rebuilt |
| `VersionConflict` while materialising | The inputs of a derived table changed under the same version. Rebuild with `materialize_features.py --replace`, or `--force` to refresh everything |
| The app answers 503 `MATCH_NOT_PROCESSED` ("Processed match data is unavailable") | The store file does not exist. Run the pipeline in [getting started](getting-started.md) |
| 404 `MATCH_NOT_PROCESSED` for a match id | Only the two configured matches in `config/settings.json` are served |
| Pose looks slightly offset from tracking | Pose and tracking are produced separately; in the official sample the median XY difference is 0.36 m. Nothing is shifted or corrected |

## The server and the browser

| Symptom | Cause and fix |
|---|---|
| The port is already in use | Start with another one: `python -m pose2pitch --port 8001` |
| The page is blank or the console says a module "does not provide an export" | A browser mixed cached and new files. Hard-reload (Ctrl+Shift+R). The server sends `Cache-Control: no-cache`, so this should be rare |
| "3D is unavailable in this browser. Showing the tracking map." | WebGL could not start (hardware acceleration off, a remote session or an old driver). The 2D map and the 2D pose projections still work. Enable hardware acceleration or use a recent Chrome, Edge or Firefox |
| The cover animation is jerky or too fast | Turn animation off with **Motion off** in the header, or enable the system reduced-motion setting |
| "No tracking recorded at this moment" | SkillCorner has no tracking for that instant (before kick-off, half-time, or a gap). Use **Next duel** or the timeline to move on |
| A layer is switched off or says it could not load | Layers are optional. The replay continues; reload the page to ask again. If the control model stops answering, the page says so and retries after 3 s |
| Many club badges or photos are neutral | Images are optional and never downloaded. See *Optional local club badges* in [getting started](getting-started.md#optional-local-club-badges) |

## Models, evidence and research records

| Symptom | Cause and fix |
|---|---|
| Model cards read "Not checked yet" | The card's numbers come from an experiment record under `outputs/experiments/`, which is created by the research pipeline. Run `python scripts/research/run_pose_evidence.py` (see [research](research.md#regenerating-the-records)) |
| The Defensive Twin study is unavailable (`research_record_missing` or `clean_full_data_run_required`) | The record is missing, or came from a run on a dirty worktree or from partial data. Regenerate it on a clean commit with the full archives |
| `run_pose_evidence.py` stops with "tracked files have uncommitted changes" | Experiment records name the commit, so tracked files must be clean. Commit or stash, or pass `--allow-dirty` for a non-citable local run |
| An experiment runner says "a clean source revision is required" or "run already recorded in the output directory" | Runs refuse a dirty tree, and never overwrite a record. Use a clean commit and a new output folder (or remove the old record deliberately) |
| An evidence runner refuses to start | It needs the full verified pose archives for every match. Evidence runs never use the sample |
| Numbers differ slightly from [research](research.md) | Regenerated records record the commit, seed and environment. Compare against the stated intervals, and check the pinned requirements and the seed |

## The static viewer and the demo

| Symptom | Cause and fix |
|---|---|
| `portal-dist/index.html` does not open | Use a recent browser with gzip decompression, import maps and Web Crypto. Build it first with `python scripts/portal/build_portal.py` |
| **Open match package** rejects a file | Only `.p2p` files exported locally from a trusted store are read. Malformed, oversized or incomplete files are rejected without fetching anything. Reselect the files after a reload; the viewer keeps no handle |
| The demo does not say "Available offline" | The service worker has not cached the viewer yet. Revisit online once, and reopen the same URL without query parameters. If the browser cleared site storage, revisit online or use the standalone file |
| Club logos do not appear in the viewer | Choose **Add club logos** before opening a match and select the SVG files. The demo always uses neutral badges |

## Tests and tools

| Symptom | Cause and fix |
|---|---|
| Browser tests are skipped | Playwright is not installed. Install `requirements-dev.txt` and run `python -m playwright install chromium` |
| `check_docs.py` reports a missing path or link | A backticked repository path or a relative link does not exist, or a page under `docs/` is not linked from `docs/README.md`. Fix the path or add the link |
| `release_check.py` reports the README as too long | The competition README allows at most 1000 words (table cells count, code blocks do not) and two figures or tables |
| `check_commits.py` rejects a commit | Use an imperative subject of at most 72 characters, with no `fixup!`, `squash!` or `WIP`, and no local paths in the message |

If the problem is not listed, open an issue with the command you ran, its full output and your Python and browser versions. Do not attach match data or processed packages.
