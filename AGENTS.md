# AGENTS.md — mandatory instructions for coding agents

This is the only normative instruction file for AI coding agents (and the house rules
for human contributors). Read it in full before changing code, data contracts, metrics,
visualisations or documentation. Where another document disagrees with it, this file
wins; fix the other document.

## Authoritative hierarchy

| File | Role |
|---|---|
| `AGENTS.md` | these rules |
| `docs/README.md` | the documentation index: architecture, data, methods and metrics, research, API, development |
| `docs/research.md` | the experiments: hypotheses, success criteria and recorded outcomes |
| `CONTRIBUTING.md` | branches, pull requests and the quality gates |

The documentation in `docs/` describes the system as built and is normative for its
topic: change it together with the code it describes.

## Mission

Pose2Pitch is a reproducible football defensive-analysis product. Its research engine
is called Defensive Twin. It uses only the configured SkillCorner competition data
(two pose-enabled matches, `1925299` and `1996435`). The narrow research question is:
what does 3D body pose add beyond XY tracking?

## 1. Competition and data boundary

1. Use **only** SkillCorner competition data and prior Analytics Cup data allowed by
   the rules ([data boundary](docs/data.md)).
   Never use external match video, broadcast frames, or external tracking, event,
   scouting or scraped data.
2. Internet research may inform libraries and general methods. It must never add
   football observations or labels that are not in the allowed data. Never hard-code
   player identities or facts from outside knowledge.
3. **Images.**
   - Never download or commit photos, faces, logos or other sports imagery.
   - The only exception is optional presentation assets that the user supplies
     locally (`Players/`, `Club Logos/`). `scripts/pipeline/prepare_assets.py` maps them into
     gitignored `web/assets/teams/…`.
   - They are UI-only: never committed, never required (fallbacks exist), and never
     used in features, models, tests, experiments or outputs.
   - The competition deliverable omits them unless the organisers approve.
4. `data/raw/` is immutable source data. Never rewrite, re-encode or commit raw files.
   The public repository contains code, small synthetic fixtures, documentation and
   instructions only. Generated records, reports and logs go to the gitignored
   `outputs/` folder.
5. If a feature would need prohibited data, stop and document the conflict. Do not
   silently move the competition boundary.

## 2. Data and analytics rules

1. Preserve SkillCorner identifiers exactly (`match_id`, `player_id`, `team_id`,
   `event_id`); never renumber them.
2. The canonical key is `(match_id, period, timestamp_ms)`. The match clock repeats
   across periods. Tracking is 10 Hz and pose is 25 Hz: join them through
   timestamps and explicit rate conversion, never by assuming frame ids are identical.
3. Missing stays missing. Do not create long synthetic pose sequences by
   interpolation, and do not fabricate timestamps or fill gaps for visual smoothness.
4. Pose uncertainty (`p90_mae_cm`) is data. Propagate it into confidence or filtering
   decisions; never discard it silently.
5. Body facing from a shoulder or hip axis has a 180° ambiguity. Never claim an
   unambiguous facing without an explicit resolver and confidence.
6. Every derived metric is deterministic, versioned (`metric_version`), documented,
   and carries a quality or confidence field where relevant. Never overwrite source
   columns with derived values.
7. Label lineage with one of `SOURCE` (copied from SkillCorner), `NORMALIZED`
   (type, unit or time normalization only), `DERIVED` (deterministic derived feature)
   or `EXPERIMENTAL` (unvalidated research metric or heuristic). The UI distinguishes
   observed, interpolated, derived, unavailable and low-confidence values, and labels
   DRS visibly as experimental.
8. No diagnosis, injury prediction, injury probability or medical claim. This is sports
   analytics. The one allowed signal is the `body_load_v1` potential-risk action flag
   ([methods and metrics](docs/methods-and-metrics.md)): deterministic, versioned,
   labelled experimental, and always shown with the statement that it does not predict
   an injury.

## 3. Scientific integrity

1. Commit the hypotheses, eligibility rules and success criteria of a confirmatory
   experiment (in `docs/research.md`) before results exist. Never edit a
   pre-registration, criterion or recorded outcome after the fact. Version a new
   experiment instead (`exp_YYYYMMDD_<slug>_vNN`).
2. The research runners write each record to `outputs/experiments/<id>/` (gitignored):
   parameters, data manifest with checksums, environment, metrics and run state. A
   record is regenerated, never edited. Keep negative results and mark smoke runs
   (`not_evidence: true`). Correct an error with an erratum and a new version.
3. Evidence runs execute on a clean commit with the full verified pose archives. Smoke
   or partial-data runs are never cited as evidence.
4. Fit and evaluate with leakage controls: held-out matches, decision-time features
   only, no event-derived labels as predictors. Never report only cherry-picked
   moments.
5. Use the strongest wording the evidence supports and no stronger
   ([research](docs/research.md)). Never present a heuristic as validated.
   `tested` means software tests pass; it never implies scientific validity.
6. Do not change metric formulas, hypotheses, outcomes or criteria as a side effect of
   other work, and do not mark open research complete.

## 4. Engineering and security

1. The public application works with open-source Python only: FastAPI, DuckDB, and
   vanilla ES modules served as static files. No proprietary software and no Node/npm.
2. Add a dependency only when the standard library, NumPy or DuckDB cannot reasonably
   do the job. Pin every requirement with `==`.
3. Never commit secrets, tokens, raw or processed data, pose archives, local
   databases or caches (`tools/repo_hygiene.py` enforces this). The public data path
   needs no secret.
4. Before changing a data contract, API response schema or metric definition, update
   the corresponding page in `docs/` and add or modify tests in the same change.
   Record the reason in `docs/architecture.md` when a change affects architecture,
   synchronization, metric semantics, score weights or persistent storage.
5. API errors carry a stable code and a meaningful message. Missing optional assets
   fall back correctly.
6. Work on a branch and never push directly to `main`. Do not rewrite shared history.

## 5. Required implementation order

For a new feature:

1. identify source fields and lineage;
2. define canonical types and null behaviour;
3. implement pure analytics functions first;
4. write unit tests for geometry and edge cases;
5. implement the data-store and query layer;
6. expose an API endpoint only after the function is testable;
7. implement the UI with graceful missing-data behaviour;
8. version the experiment and update `docs/research.md` when a change affects research
   conclusions.

## 6. Naming

- Python: `snake_case` modules, functions and variables; `PascalCase` classes;
  `UPPER_SNAKE_CASE` constants.
- JavaScript: `camelCase` functions and variables; `PascalCase` classes.
- Database columns: `snake_case`, with units where ambiguous (`_m`, `_mps`, `_deg`,
  `_ms`, `_cm`).
- Match directories: the raw integer match id (`1925299`). Player assets: the raw
  SkillCorner player id (`<player_id>.webp`).
- Experiment ids: `exp_YYYYMMDD_<slug>_vNN`.
- Code: analytics live in the `pose2pitch/` subpackage of their domain (`data`, `body`,
  `space`, `match`, `twin`, `research`, `api`, `portal`); command-line scripts in the
  `scripts/` folder of their role (`pipeline`, `research`, `portal`, `checks`).

## 7. Stop and ask a human when

- a competition rule's interpretation is uncertain, or a feature needs external
  football data or assets;
- a metric target definition is ambiguous, or a source schema differs materially from
  the documentation;
- results contradict expected behaviour and the root cause is unknown;
- a change would invalidate existing experiment lineage or delete uncertain material.

## 8. Definition of done

A change is done only when:

- source lineage is known, and every new UI value has a defined source or formula;
- the quality gates pass: `python -m pytest -q`, `ruff format --check .`, `ruff check .`,
  `python tools/check_docs.py`, `python tools/repo_hygiene.py`, and
  `python scripts/pipeline/validate_data.py` against an available processed store;
- no secrets, raw data or prohibited assets are added to Git, and the data boundary in
  `docs/data.md` still holds;
- reproducibility instructions (`README.md`, `docs/getting-started.md`) remain valid;
- the documentation and, for user-visible changes, `CHANGELOG.md` are updated;
- metric changes carry a new version and experiment evidence;
- analytics claims do not exceed the available evidence.

Never report success without running the relevant checks. State what was not run.
