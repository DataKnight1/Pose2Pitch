# AGENTS.md — Mandatory Instructions for AI Coding Agents

This file is normative. Any autonomous or semi-autonomous coding agent working in this repository must follow it before modifying code, data contracts, metrics, visualisations or documentation.

## 1. Source and competition safety

1. Use **only** the SkillCorner competition data and prior Analytics Cup data explicitly allowed by the competition rules.
2. Do not download or integrate broadcast video, player photos, club logos, external event data, external tracking data, scouting data or scraped match information into the competition project.
3. Internet research may be used to understand programming libraries or general methods, but **not to add football observations or labels** that are absent from the allowed dataset.
4. Raw SkillCorner data is never committed to Git. The public repository contains code, small synthetic fixtures, manifests, documentation and reproducible instructions only.
5. Do not add proprietary software dependencies. The submission must execute with open-source tooling.
6. Do not silently change the competition boundary. If a requested feature would require prohibited data, stop and document the conflict.

## 2. Required reading order

Before implementation, read:

1. `docs/spec/01_COMPETITION_RULES.md`
2. `docs/spec/02_SOURCE_REGISTRY.md`
3. `docs/spec/06_DATA_CONTRACTS.md`
4. `docs/spec/08_POSE_ANALYTICS.md`
5. `docs/spec/09_DEFENSIVE_METRICS.md`
6. the relevant ADRs in `docs/spec/adr/`

## 3. Engineering rules

- Raw input is **immutable**.
- Preserve SkillCorner identifiers exactly; never re-number `match_id` or `player_id` for convenience.
- Use canonical `timestamp_ms` + `period` for synchronization; do not join pose and tracking by assuming frame numbers are directly interchangeable.
- Tracking is 10 Hz; pose is 25 Hz. Frame mapping and interpolation must follow the documented data contract.
- Pose can be absent. Never invent a full skeleton for a long missing interval.
- Every derived metric must expose a `metric_version` and, where relevant, a confidence/quality field.
- Uncertainty (`p90_mae_cm`) is part of the data, not noise to discard silently.
- A dashboard state must distinguish **observed**, **interpolated**, **derived**, **unavailable** and **low-confidence** values.
- Avoid medical or injury-risk claims. The project performs sports analytics, not diagnosis.

## 4. Change protocol

For every non-trivial change:

1. Identify requirement or issue.
2. Inspect source schema and existing tests.
3. Write/update the data contract first when schema changes.
4. Add or update tests.
5. Implement smallest coherent change.
6. Run lint, type checks and tests.
7. Update docs in the same commit.
8. Record an ADR if the change affects architecture, synchronization, metric semantics, score weights or persistent storage.
9. For a metric change, create or update an experiment report and note the previous version.

## 5. Forbidden shortcuts

Do not:

- hard-code player identities from external knowledge;
- use decorative player faces from the internet;
- claim that a heuristic score is scientifically validated when it is not;
- fit and evaluate a model on the same event windows without leakage controls;
- report only cherry-picked moments;
- interpolate pose through long gaps to make the replay visually smooth;
- overwrite source columns with derived values;
- commit secrets, API tokens, raw 3.3 GB pose archives or local experiment databases;
- add a dependency merely to solve a trivial calculation already covered by NumPy/standard library.

## 6. Definition of done

A task is complete only when:

- source lineage is known;
- competition-policy checks pass;
- relevant tests pass;
- documentation is synchronized;
- no raw/prohibited data is committed;
- reproducibility instructions remain valid;
- new visible UI values have a defined source or formula;
- metric changes have version + experiment evidence.

## 7. Agent output conventions

When reporting work, state:

- files changed;
- data contracts affected;
- tests executed and results;
- assumptions introduced;
- unresolved risks;
- whether an ADR/experiment was created.

Never report success without running the relevant checks.
