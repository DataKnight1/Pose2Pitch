# Quick start

## Windows — full official data

Double-click `RUN_DEFENSIVE_TWIN.bat`.

The first run creates `.venv`, installs dependencies, downloads the two official pose-enabled matches, processes them, builds the derived tables that Insights and Match Studio need, starts the API/UI, and opens the browser. Re-running is incremental: valid downloads are reused, current matches are skipped, and derived tables are rebuilt only when their inputs changed. A match stored by an older pipeline, or with a different pose source, is rebuilt automatically; `--force` rebuilds regardless.

## Optional local assets

Source photos belong in `Players/<club>/`, and badges in `Club Logos/`.
The full processing command imports them automatically. To refresh only assets:

```bat
python scripts\prepare_assets.py
```

Matched photo filenames are normalized to the SkillCorner full names; generated
UI copies use SkillCorner IDs. Unmatched files remain unchanged. See
the locally generated asset manifest for the complete mapping and missing portraits.

For a team with SkillCorner team ID `869`:

```text
web/assets/teams/869/logo.svg
web/assets/teams/869/players/<skillcorner_player_id>.webp
```

The dashboard has automatic fallbacks. Optional images are not needed for analytics or reproducibility.

Only the two configured SkillCorner fixtures are supported. Legacy synthetic
fixtures are removed on processing, and there is no demo launcher.

## Rebuild a processed match

```bat
.venv\Scripts\activate
python scripts\process_data.py --matches 1996435 --force
```

## Start without reprocessing

```bat
.venv\Scripts\activate
python -m app.server --open
```

## Local URL

```text
http://127.0.0.1:8000
```
