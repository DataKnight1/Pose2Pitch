# Pose2Pitch

**[SkillCorner Analytics Cup 2.0] From Body Pose to Tactical Intelligence**

**Defensive Twin** is an open-source HTML dashboard and research pipeline for reconstructing SkillCorner pose-enabled football matches and analysing defensive behaviour using tracking, 3D body pose and contextual match data.

The project is designed for the SkillCorner / PySport Analytics Cup 2.0 football challenge. The analytical thesis is deliberately narrower than "rebuild a match": **test what 3D body pose adds to defensive analysis beyond XY tracking alone**. The match reconstruction is the exploration interface around that research question.

## One-click Windows run

Double-click:

```text
RUN_DEFENSIVE_TWIN.bat
```

The script will:

1. detect Python and create `.venv`;
2. install the pinned dependencies;
3. download the two pose-enabled match packages;
4. stream/process the files into `data/processed/defensive_twin.duckdb` and prepare local UI assets;
5. start the local FastAPI server;
6. open `http://127.0.0.1:8000` in the default browser.

The first run is intentionally substantial. Tracking files are around 100 MB per match and the official body-pose archives are large. Existing valid files are reused on subsequent runs.

## Official source boundaries

The downloader uses only the official competition sources configured in `config/settings.json`:

- SkillCorner GitHub repository: `SkillCorner/opendata` for match metadata, tracking, dynamic events and phases of play.
- SkillCorner Hugging Face dataset: `SkillCorner/opendata-bodypose` for the two full body-pose archives. The GitHub repository itself documents that the full pose files are hosted there rather than in GitHub.

No broadcast video is required or downloaded. The application is a synthetic reconstruction from data.

## Supported pose matches

| Match ID | Fixture |
|---:|---|
| `1925299` | Brisbane Roar vs Perth Glory |
| `1996435` | Sydney FC vs Adelaide United |

## Local visual assets

The UI supports optional local presentation assets without making analytics depend on them:

```text
web/assets/teams/<team_id>/logo.svg
web/assets/teams/<team_id>/players/<player_id>.webp
```

Included team directories:

```text
1802  Brisbane Roar
871   Perth Glory
869   Sydney FC
866   Adelaide United
```

Place source photos under `Players/<club>/` and badges under `Club Logos/`.
Processing automatically runs the optional asset preparation step, or run it alone:

```bash
python scripts/prepare_assets.py --dry-run
python scripts/prepare_assets.py
```

The explicit mapping is in `config/visual_assets.json`. Matched photos are renamed
to SkillCorner's full player names and converted to ID-named WebP files for the UI.
Unmatched files are retained; missing portraits use `Players/No Photo.png` when
provided, otherwise the built-in neutral fallback.
`web/assets/manifest.json` records mappings and missing assets. The application
uses SkillCorner names, never photo filenames, for player identity.

If an image is absent, the application automatically uses a neutral generated fallback. External photos/logos are intentionally ignored by Git so a competition submission remains reproducible without them. Confirm any competition use of third-party visual assets with the organisers before publishing them.

## Match Workspace and Native Readers

The match pitch uses locally bundled Three.js with orbit, zoom, broadcast,
overhead and player-follow cameras, plus fullscreen. Measured selected-player
pose and team-wide articulated bodies use one timestamp-aligned pose buffer.
Every tracked player with available joints has a body; missing poses use flat
tracking markers labelled `NO POSE`. The first view starts at the first stored
pose. Short 200 ms sample intervals are blended for display only; long gaps and
period boundaries are never filled. Unresolved facing does not
produce an invented player POV.

The transport supports frame steps, five-second jumps, 0.25x to 4x playback,
cached minute windows and scrubbing that resumes on release when already playing.
The **SkillCorner Readers** view opens the native Tracking Viewer and Dynamic
Events Explorer with the selected match's local source files. The first tracking
load reads approximately 100 MB; each native reader has its own clock and filters.
No Node/npm or external match data is needed. Missing source files show a retryable
error. The separate phases CSV is not a native Events Explorer input.

Browser verification: `python scripts/verify_ui.py --url http://127.0.0.1:8000`.
Native-reader verification: `python scripts/verify_readers.py --url http://127.0.0.1:8000`.
Team-pose verification (including a simulated context outage):
`python scripts/verify_team_pose.py --url http://127.0.0.1:8000`.
See [reader and playback contract](docs/spec/29_SKILLCORNER_READERS.md).
See [team pose alignment and missing-data rules](docs/spec/30_TEAM_POSE_PLAYBACK.md).

## Architecture

```text
Official SkillCorner data
        |
        v
scripts/download_data.py
        |
        v
scripts/process_data.py
        |
        v
DuckDB analytical store
        |
        v
FastAPI / app.server
        |
        v
HTML + CSS + vanilla JavaScript + Canvas
        |
        +--> reconstructed pitch
        +--> selected-player pose
        +--> defensive orientation
        +--> experimental readiness score
        +--> temporal metrics
        +--> event/phase context
```

No Node/npm build is required. The frontend is plain HTML/CSS/JavaScript and is served directly by FastAPI.

## Data store

`data/processed/defensive_twin.duckdb` contains normalized tables:

- `matches`
- `teams`
- `players`
- `tracking_players`
- `tracking_ball`
- `pose_metrics`
- `pose_skeletons`
- `dynamic_events`
- `phases_of_play`
- `processing_runs`

Raw downloads stay immutable in `data/raw/` and are excluded from Git.

## Experimental analytics

The current `DRS 0.1` score is an **experimental, interpretable research metric**, not a validated coaching truth. It combines:

- spatial pressure readiness;
- body orientation relative to the ball;
- defensive stance geometry;
- movement readiness;
- pose-estimation confidence/context.

All components are returned separately by the API. Do not report the composite score without its version and component values.

## Development commands

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python scripts/download_data.py --matches 1925299 1996435
python scripts/process_data.py --matches 1925299 1996435
python -m app.server --open
```

Only the two configured official fixtures are available. Processing removes legacy
synthetic fixture records; no demo launcher or synthetic data generator is included.

## Tests

```bash
pytest -q
python scripts/validate_data.py
```

## Documentation for AI agents

Start with:

1. `AGENTS.md`
2. `docs/spec/03_PRODUCT_REQUIREMENTS.md`
3. `docs/spec/04_DASHBOARD_VISUAL_SPEC.md`
4. `docs/spec/06_DATA_CONTRACTS.md`
5. `docs/spec/08_POSE_ANALYTICS.md`
6. `docs/spec/09_DEFENSIVE_METRICS.md`
7. `docs/spec/14_TESTING_AND_VALIDATION.md`

The original complete specification pack is embedded under `docs/spec/`.

## Competition-safety principle

The reproducible public build must function with only the permitted SkillCorner datasets and open-source software. Optional local faces/logos are presentation-only and must never affect calculations, experiments, tests or required UI flows.
