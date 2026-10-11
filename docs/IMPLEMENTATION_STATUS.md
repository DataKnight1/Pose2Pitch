# Implementation status

Live task states are in `delivery/tasks.json` (`python tools/task_register.py board`);
per-task evidence is in `delivery/EXECUTION_RECORD.md`. This page summarizes.

## Engineering (tested)

- Verified acquisition at a pinned SkillCorner revision (LFS oids, upstream pose
  manifest, git blob ids); lineage in the store (`source_files`).
- Source contracts for all source families; reproducible source audit (0 contract
  errors on both matches and the official pose sample).
- Store contract v2: period-aware keys, no fabricated timestamps, events/phases with
  period and attack direction, half-open phase joins.
- Full-resolution pose retention v2 (audited against the official sample).
- Period-aware playback clock (ADR-0004) in API and UI.
- facing_v2 resolver (ADR-0005), skeleton quality, pose features, DRS v0.3.
- Reachability (XY + pose-conditioned variants), interception, accessible space,
  visual access, passing opportunities, tactical metrics (spec 31).
- Experiment harness with provenance; grouped splits; block bootstrap.
- Analytical API endpoints and the Analysis tab; provenance endpoint.
- Versioned derived tables with a lineage catalog (ADR-0007): `event_window`,
  `player_kinematics_10hz`, `pose_features_25hz`; idempotent, conflict-checked,
  validated, Parquet export. DRS components are still computed per request.
- CI (hygiene, release, commit messages, lint, register with evidence-path checks,
  documentation and wiki links, tests, browser tests), CodeQL, Dependabot, a tag-driven
  release workflow, the wiki source in `wiki/`, and an optional full-data workflow
  (P6-06, spec 25).
- The pipeline rebuilds a match stored by an older pipeline or from another pose file,
  and the launcher builds the derived tables (P6-05).
- Owner decisions (P6-07, 2026-10-11): the pass-choice interpretation is accepted (P3-06
  `fully_accepted`), the competition README is approved, the region is USA, and every
  2D pitch view draws +y up.
- Repository consolidation (P6-02, 2026-10-10): one agent contract (`AGENTS.md`) and
  workflow, a sectioned documentation index (`docs/README.md`), architecture specs as
  built, and one experiment-evidence rule
  (`docs/development/REPOSITORY_CONSOLIDATION.md`).
- Post-match reports with the spec 27 claim ladder and a pre-declared case-study rule
  (`case_rule_v1`), regenerated with full pose: 155 of 936 (1925299) and 183 of 1025
  (1996435) engagements meet the case-study rule (`artifacts/reports/<id>/`).

## Product experience (ux_v2, tested; human evaluation pending)

- Insight-first shell: **Insights**, **Match Studio**, **Research Lab** (spec 32); audit
  and before/after flow in `docs/product/UX_AUDIT.md`.
- Episode bundles (`episode_v1`): 10 Hz frames, explicit ±20 ms pose join, XY reach vs
  pose-conditioned boundary, cover-point DRD series, holder options every 0.5 s,
  observed next action and claim-safe narrative; cached on disk by store and code
  fingerprint. Insights (`insights_v1`) are generated from experiment records, the store
  and case_rule_v1.
- The legacy full-match workspace is unchanged in behaviour and lives in Research Lab,
  deep-linkable by match, playback clock and player.
- Tests: `tests/test_episodes.py`, `tests/test_ux_browser.py`, `tests/test_design_tokens.py`,
  batched-options equivalence in `tests/test_opportunities.py`; live: `scripts/verify_ux.py`.
- Not yet done: the task-based evaluation with unfamiliar analysts
  (`docs/product/HUMAN_EVALUATION.md`).

## Scientific status

| Question | Status |
|---|---|
| XY short-horizon movement baseline | internally validated on 2 matches (`exp_20261010_reachability_xy_baseline_v02`) |
| XY pass-choice baseline | pre-registered C1/C2 met on both held-out matches (`exp_20261010_pass_choice_xy_v01`) |
| Does pose improve movement prediction / reachability? | **Mixed, small.** The primary S1 (direction change) is not met. S2 is met: ≈1 % lower displacement error at 1–2 s. S3 is not met; a 5–6 % tighter region at 1.5–2 s is a post-hoc observation only. `exp_20261010_pose_reachability_ablation_v01` |
| Does head-based visual access improve pass-choice prediction? | **Pre-registered criterion met.** Top-1 rises from 0.33 to 0.55 / 0.32 to 0.49, Δ log-lik ≈ +0.43. *Exploratory:* the gain is mostly a late cue, with ~90 % gone by 1.5 s before release. `exp_20261010_pass_choice_xy_v01` §7–8 |
| Pose coverage and missingness | 98.3 % of *detected* player-frames have pose; detected-only scope. `exp_20261010_pose_coverage_v01` |
| Perceptual validity of visual access | not verifiable with permitted data (no gaze ground truth) |

## Not claimed

Causal effects, player rankings, injury/medical inference, calibrated biomechanics,
external validity beyond two A-League matches, awareness or perception from visual
access, or any pose finding beyond the pre-registered results above.
