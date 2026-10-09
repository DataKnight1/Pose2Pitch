# AGENTS.md — Defensive Twin implementation contract

This file is the operational contract for any AI coding agent working in this repository.

## Mission

Build a reproducible football defensive-analysis product using only the configured SkillCorner competition data. The product reconstructs the two pose-enabled matches and evaluates what 3D body pose contributes beyond XY tracking.

## Non-negotiable constraints

1. **Never use external match video or external tracking/event datasets.**
2. `data/raw/` is immutable source data. Never rewrite raw files.
3. Optional player photos and club logos are UI-only local assets. They must not enter features, models, tests or experiment outputs.
4. Every derived metric must be deterministic, versioned and documented.
5. Missing pose must remain missing. Do not create long synthetic pose sequences by interpolation.
6. Pose uncertainty (`p90_mae_cm`) must be propagated into confidence or filtering decisions.
7. Body facing from a shoulder/hip axis has a 180-degree ambiguity. Never silently claim an unambiguous facing direction without an explicit resolver and confidence.
8. Tracking is 10 Hz and body pose is 25 Hz. Join through timestamps/explicit rate conversion, never by assuming frame IDs are identical.
9. The public application must work without proprietary software and without Node/npm.
10. Before changing data contracts, API response schemas or metric definitions, update the corresponding specification in `docs/spec/` and add/modify tests.

## Required implementation order

For a new feature:

1. identify source fields and lineage;
2. define canonical types/null behaviour;
3. implement pure analytics functions first;
4. write unit tests for geometry and edge cases;
5. implement data-store/query layer;
6. expose an API endpoint only after the function is testable;
7. implement the UI with graceful missing-data behaviour;
8. record experimental changes in `experiments/` when they affect research conclusions.

## Naming

- Python: `snake_case` modules/functions/variables, `PascalCase` classes.
- JavaScript: `camelCase` functions/variables, `PascalCase` classes.
- Database columns: `snake_case`.
- Match directories: raw integer match ID (`1925299`).
- Player assets: raw SkillCorner player ID (`<player_id>.webp`).
- Experiment IDs: `exp_YYYYMMDD_<slug>_vNN`.

## Data lineage labels

Use one of:

- `SOURCE`: copied directly from SkillCorner data.
- `NORMALIZED`: type/unit/time normalization only.
- `DERIVED`: deterministic derived feature.
- `EXPERIMENTAL`: unvalidated research metric or heuristic.

The UI must visibly label `DRS` as experimental.

## Definition of done

A change is done only when:

- tests pass;
- `python scripts/validate_data.py` succeeds for an available processed DB;
- no secrets/data are added to Git;
- API errors are meaningful;
- missing optional assets fall back correctly;
- documentation is updated;
- analytics claims do not exceed the available evidence.

See `docs/spec/` for the full methodology, product and competition specification.
