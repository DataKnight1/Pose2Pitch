# Data directories

- `raw/`: immutable official downloads, excluded from Git.
- `processed/`: generated DuckDB store, excluded from Git.
- `cache/`: disposable files, such as saved episodes (`cache/episodes/`) and whole-match
  layers (`cache/layers/`). Each file name carries the store version and a code
  fingerprint, so a rebuild or a code change never serves an old file. Deleting the folder
  is always safe.

The project never commits SkillCorner competition data. `RUN_DEFENSIVE_TWIN.bat` recreates the local data state from configured official sources.
