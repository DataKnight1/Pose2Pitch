# AGENTS.md — mandatory instructions for coding agents

This is the only normative instruction file for AI coding agents (and the house rules
for human contributors). Read it in full before changing code, data contracts, metrics,
visualisations or documentation. Where another document disagrees with it, this file
wins; fix the other document.

## Authoritative hierarchy

| File | Role |
|---|---|
| `AGENTS.md` | these rules |
| `docs/development/AGENT_WORKFLOW.md` | the execution procedure: intake, order of work, quality gates, evidence, reporting |
| `delivery/tasks.json` | the live task backlog (status, dependencies, evidence) |
| `delivery/EXECUTION_RECORD.md` | progress and evidence, one entry per task or session |
| `tools/task_register.py` | task validation: `check`, `board`, `ready` |

Everything else is reference material, indexed in `docs/README.md`. Numbered
specifications in `docs/spec/` are normative for their topic. ADRs in `docs/spec/adr/`
record decisions, including superseded ones. `docs/archive/` is historical and never
normative.

## Mission

Pose2Pitch is a reproducible football defensive-analysis product. Its research engine
is called Defensive Twin. It uses only the configured SkillCorner competition data
(two pose-enabled matches, `1925299` and `1996435`). The narrow research question is:
what does 3D body pose add beyond XY tracking?

## 1. Competition and data boundary

1. Use **only** SkillCorner competition data and prior Analytics Cup data allowed by
   the rules (`docs/spec/01_COMPETITION_RULES.md`, `docs/spec/02_SOURCE_REGISTRY.md`).
   Never use external match video, broadcast frames, or external tracking, event,
   scouting or scraped data.
2. Internet research may inform libraries and general methods. It must never add
   football observations or labels that are not in the allowed data. Never hard-code
   player identities or facts from outside knowledge.
3. **Images.**
   - Never download or commit photos, faces, logos or other sports imagery.
   - The only exception is optional presentation assets that the user supplies
     locally (`Players/`, `Club Logos/`). `scripts/prepare_assets.py` maps them into
     gitignored `web/assets/teams/…`.
   - They are UI-only: never committed, never required (fallbacks exist), and never
     used in features, models, tests, experiments or outputs.
   - The competition deliverable omits them unless the organisers approve
     (spec 01, `docs/spec/20_SUBMISSION_CHECKLIST.md`).
4. `data/raw/` is immutable source data. Never rewrite, re-encode or commit raw files.
   The public repository contains code, small synthetic fixtures, manifests,
   documentation and instructions only.
5. If a feature would need prohibited data, stop and document the conflict. Do not
   silently move the competition boundary.

## 2. Data and analytics rules

1. Preserve SkillCorner identifiers exactly (`match_id`, `player_id`, `team_id`,
   `event_id`); never renumber them.
2. The canonical key is `(match_id, period, timestamp_ms)`. The match clock repeats
   across periods (ADR-0004). Tracking is 10 Hz and pose is 25 Hz: join them through
   timestamps and explicit rate conversion, never by assuming frame ids are identical.
3. Missing stays missing. Do not create long synthetic pose sequences by
   interpolation, and do not fabricate timestamps or fill gaps for visual smoothness.
4. Pose uncertainty (`p90_mae_cm`) is data. Propagate it into confidence or filtering
   decisions; never discard it silently.
5. Body facing from a shoulder or hip axis has a 180° ambiguity. Never claim an
   unambiguous facing without an explicit resolver and confidence (ADR-0005).
6. Every derived metric is deterministic, versioned (`metric_version`), documented,
   and carries a quality or confidence field where relevant. Never overwrite source
   columns with derived values.
7. Label lineage with one of `SOURCE` (copied from SkillCorner), `NORMALIZED`
   (type, unit or time normalization only), `DERIVED` (deterministic derived feature)
   or `EXPERIMENTAL` (unvalidated research metric or heuristic). The UI distinguishes
   observed, interpolated, derived, unavailable and low-confidence values, and labels
   DRS visibly as experimental.
8. No medical, injury-risk or diagnostic claims. This is sports analytics.

## 3. Scientific integrity

1. Commit the hypotheses, eligibility rules and success criteria of a confirmatory
   experiment (the experiment `README.md`) before results exist. Never edit a
   pre-registration, criterion or recorded outcome after the fact. Version a new
   experiment instead (`exp_YYYYMMDD_<slug>_vNN`).
2. Experiment records in `experiments/<id>/` are immutable evidence. Keep superseded
   runs, negative results, smoke runs (`not_evidence: true`), data manifests and
   checksums. Correct an error with an erratum and a new version, never by rewriting.
3. Evidence runs execute on a clean commit with the full verified pose archives. Smoke
   or partial-data runs are never cited as evidence.
4. Fit and evaluate with leakage controls: held-out matches, decision-time features
   only, no event-derived labels as predictors. Never report only cherry-picked
   moments.
5. Use the strongest wording the evidence supports and no stronger
   (`docs/spec/27_ANALYTICAL_REPORTING.md`). Never present a heuristic as validated.
   `tested` means software tests pass; it never implies scientific validity.
6. Do not change metric formulas, hypotheses, outcomes or criteria as a side effect of
   other work. Do not reset task statuses, and do not mark blocked research complete.

## 4. Engineering and security

1. The public application works with open-source Python only: FastAPI, DuckDB, and
   vanilla ES modules served as static files. No proprietary software and no Node/npm
   (ADR-0006).
2. Add a dependency only when the standard library, NumPy or DuckDB cannot reasonably
   do the job. Pin every requirement with `==`.
3. Never commit secrets, tokens, raw or processed data, pose archives, local
   databases or caches (`tools/repo_hygiene.py` enforces this). The public data path
   needs no secret.
4. Before changing a data contract, API response schema or metric definition, update
   the corresponding specification in `docs/spec/` and add or modify tests in the
   same change. Record an ADR when a change affects architecture, synchronization,
   metric semantics, score weights or persistent storage.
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
8. record experimental changes in `experiments/` when they affect research conclusions.

## 6. Naming

- Python: `snake_case` modules, functions and variables; `PascalCase` classes;
  `UPPER_SNAKE_CASE` constants.
- JavaScript: `camelCase` functions and variables; `PascalCase` classes.
- Database columns: `snake_case`, with units where ambiguous (`_m`, `_mps`, `_deg`,
  `_ms`, `_cm`).
- Match directories: the raw integer match id (`1925299`). Player assets: the raw
  SkillCorner player id (`<player_id>.webp`).
- Experiment ids: `exp_YYYYMMDD_<slug>_vNN`. ADRs: `NNNN-short-kebab-title.md`.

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
- the quality gates in `docs/development/AGENT_WORKFLOW.md` pass. These include the
  tests, `ruff check .`, `python tools/task_register.py check`,
  `python tools/check_docs.py`, and `python scripts/validate_data.py` against an
  available processed store;
- no secrets, raw data or prohibited assets are added to Git, and the competition
  checks in spec 01 still hold;
- reproducibility instructions (`README.md`, `docs/spec/15_REPRODUCIBILITY.md`) remain valid;
- documentation, `delivery/tasks.json` and `delivery/EXECUTION_RECORD.md` are updated;
- metric changes carry a new version and experiment evidence;
- analytics claims do not exceed the available evidence.

Never report success without running the relevant checks. State what was not run.

## Former rule numbers

ADRs and audits written before 2026-10-10 cite the ten numbered constraints of the
earlier AGENTS.md. They map to this file as follows:

| Former rule | Now | Subject |
|---|---|---|
| 1 | §1.1 | no external video or external tracking/event data |
| 2 | §1.4 | `data/raw/` is immutable |
| 3 | §1.3 | optional photos and logos are UI-only |
| 4 | §2.6 | deterministic, versioned, documented metrics |
| 5 | §2.3 | missing pose stays missing |
| 6 | §2.4 | propagate pose uncertainty |
| 7 | §2.5 | facing ambiguity needs a resolver and confidence |
| 8 | §2.2 | join 10 Hz and 25 Hz by timestamps |
| 9 | §4.1 | no proprietary software, no Node/npm |
| 10 | §4.4 | specs and tests change with contracts and metrics |
