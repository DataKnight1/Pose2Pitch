# Reconciled Task Register (P0-04)

## Delivery Kit status

The Agent Delivery Kit referenced in the execution protocol
(`agents/START_HERE_PROMPT.md`, `agents/ORCHESTRATOR.md`, `delivery/tasks.json`,
`delivery/TASKS_BOARD.md`, `tools/agent_orchestrator.py`, `specs/`) was searched for
on 2026-10-10 in the working tree, on every remote branch (`git ls-remote` shows only
`main`) and across the container filesystem. **It does not exist.** No task status
was imported from it and no orchestrator command was run.

Replacement, per the protocol's fallback rule:

- `delivery/tasks.json` — the single authoritative backlog (machine-readable).
- `tools/task_register.py check|board|ready` — validates statuses, dependencies,
  acyclicity and evidence paths (`tests/test_task_register.py`).
- `docs/audit/EXECUTION_RECORD.md` — per-task evidence in the protocol's format.

Authority used instead of the kit: `AGENTS.md`, `docs/spec/*` (notably 06, 08, 09,
10, 14, 19, 23, 30) and the upstream SkillCorner documentation, with the precedence
in `docs/spec/02_SOURCE_REGISTRY.md`.

## Status vocabulary

`not_started → ready → in_progress → implementation_complete → tested →
scientifically_validated → human_review_required → fully_accepted`, plus `blocked`.
`tested` means software tests pass; it never implies scientific validity.
`scientifically_validated` requires an experiment report with out-of-sample
evidence. `fully_accepted` requires recorded human approval (none exists yet).

## Reconciliation of existing roadmap (spec 17) with the protocol phases

| Spec 17 phase | Protocol task(s) | Existing implementation | Decision |
|---|---|---|---|
| 0 Compliance lock | P0, P6-01 | AGENTS.md, licence, .gitignore present; ADRs 1–3 proposed | keep; add CI data-file scan |
| 1 Data ingestion | P1-01/02/03 | ingestion + pose retention v2 | keep retention v2; add contracts, verified acquisition |
| 2 Synchronization | P1-04 | none materialized; queries period-ambiguous (D1) | ADR-0004 playback clock + `app/sync.py` |
| 3 Pose feature engine | P1-06, P2-03, P3-01 | `app/metrics.py` partial; resolver circular (D4) | ADR-0005 resolver; new `app/pose_features.py` |
| 4 Defensive context | P1-05, P1-08 | snapshot-time context; fixed own goal (D2) | `app/pitch_geometry.py`, `app/event_context.py` |
| 5 Core experiments | P2-07, P3-06, P4-01 | none | experiment harness + pre-registration |
| 6 DRS v0.x | P2-06 (metric governance) | DRS 0.1/0.2 with D5 | DRS 0.3: no confidence component, no silent reweight |
| 7 API | P5-02 | dashboard endpoints | extend, keep backwards compatibility |
| 8/9 2D/3D UI | P5-03 | implemented | preserve; period-aware clock; add overlays |
| 10 Communication | P7-01 | none | case-study rules after experiments |
| 11 Reproducibility | P1-02, P6-01, P8-01 | pinned requirements | pinned upstream revision + checksums |
| 12 Competition package | P8-01 | none | later |

Duplicated/outdated items: spec 05's React/Parquet/`uv`/`pnpm` design is superseded by
the as-built vanilla-JS + DuckDB architecture (ADR-0006). The original roadmap's
"tracking-only benchmark" and the protocol's P2-02 are the same task.

## Blockers

| Blocker | Affects | Needed |
|---|---|---|
| `huggingface.co` denied by environment egress policy | P1-03 (full archives), P1-07, P2-03/04/07 full-match runs, P3-01..06 full-match runs | allow `huggingface.co` (and its LFS/Xet download hosts) in the environment network settings, or place the two verified archives in `data/raw/<id>/` |
| No human/expert labels, no gaze ground truth | P3-06 perceptual validity | out of scope under competition rules; must be stated as unverified |

The live status of each task is in `delivery/tasks.json`; run
`python tools/task_register.py board`.
