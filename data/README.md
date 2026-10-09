# Data directories

- `raw/`: immutable official downloads, excluded from Git.
- `processed/`: generated DuckDB store, excluded from Git.
- `cache/`: disposable temporary files.

The project never commits SkillCorner competition data. `RUN_DEFENSIVE_TWIN.bat` recreates the local data state from configured official sources.
