# Step-by-Step Implementation Roadmap (historical, September 2026)

> **Archived 2026-10-10.** This is the original plan (formerly `docs/spec/17_ROADMAP.md`).
> It is not a live backlog: task status lives only in
> [`delivery/tasks.json`](../../delivery/tasks.json) (`python tools/task_register.py board`).
> The plan below is unchanged. The table maps each phase to the tasks that replaced it,
> with their status on 2026-10-10.

| Phase | Tasks | Status (2026-10-10) | What was built, and where the plan was not followed |
|---|---|---|---|
| 0 Compliance lock | P0-01..P0-04, P6-01 | tested | AGENTS.md, licence, `.gitignore`, hygiene and release checks in CI |
| 1 Data ingestion | P1-01, P1-02, P1-03 | tested | verified acquisition at a pinned revision, source contracts, full-resolution pose. Stored in DuckDB, not staged Parquet (ADR-0006) |
| 2 Synchronization | P1-04 | tested | `(period, timestamp_ms)` keys and a derived playback clock (ADR-0004). No `player_frame_25hz` table: pose is joined to 10 Hz frames by timestamp where needed |
| 3 Pose feature engine | P1-06, P2-03, P3-01 | tested | skeleton quality, facing_v2 resolver (ADR-0005), `pose_features_25hz`. Spec 10's EXP list was replaced by the pre-registered experiments in `experiments/registry.md` |
| 4 Defensive context | P1-05, P1-08 | tested | period-aware attacking direction, event windows. No `defensive_features_25hz` table: DRS components are computed per request |
| 5 Core research experiments | P1-07, P2-02, P2-07, P3-05, P3-06, P4-01 | P2-02 scientifically_validated; P3-06 human_review_required; others tested | XY baselines validated internally; pose ablation S1 not met, S2 met (small), S3 not met; pass-choice pose arm criterion met (mainly a late cue) |
| 6 DRS v0.x | P2-06 | tested | DRS v0.3 without a confidence component; weights are not calibrated |
| 7 API | P5-02 | tested | analytical endpoints with provenance (spec 23) |
| 8–9 2D first, 3D twin | P5-03, P5-04 | tested; P5-04 human_review_required | Research Lab workspace (2D, 3D, POV), Insights and Match Studio (spec 32) |
| 10 Communication layer | P7-01, P5-04 | tested; P5-04 human_review_required | post-match reports with a pre-declared case-study rule (`case_rule_v1`); episode comparison in Match Studio |
| 11 Reproducibility hardening | P1-02, P6-01, P8-01 | tested; P8-01 human_review_required | pinned revision and checksums; pinned `requirements*.txt` instead of `uv`/`pnpm` lockfiles |
| 12 Competition package | P8-01 | human_review_required | competition README, pitch and tag still open (`docs/release/RELEASE_READINESS.md`) |

---

The order is deliberate: analytical correctness before visual polish.

## Phase 0 — Compliance lock (Day 1)

- freeze source registry;
- create `AGENTS.md`;
- add licence;
- add `.gitignore` protecting raw data;
- confirm no external video/face/logo dependency;
- open ADR-0001 for canonical clock.

**Exit:** competition-safe repository scaffold.

## Phase 1 — Data ingestion (Days 2–5)

- clone/read SkillCorner helpers;
- acquire pose archives officially;
- stream pose sample/full match;
- normalize match/player/tracking/ball/pose/event tables;
- build data-quality report.

**Exit:** validated staged Parquet for both matches.

## Phase 2 — Synchronization (Days 5–7)

- canonical 25 Hz clock;
- tracking interpolation;
- exact alignment tests;
- missingness flags;
- player substitution boundaries.

**Exit:** `player_frame_25hz` with provenance.

## Phase 3 — Pose feature engine (Week 2)

- joint angles;
- shoulder/hip axes;
- facing-direction candidates;
- sign disambiguation;
- pose quality/confidence;
- stance and trunk features.

Run EXP-001/002/003.

**Exit:** robust orientation feature with coverage/quality report.

## Phase 4 — Defensive context (Week 3)

- nearest/relevant attacker;
- ball/goal bearings;
- goal-side geometry;
- defensive line/team context;
- event and phase joins.

**Exit:** `defensive_features_25hz` without composite score.

## Phase 5 — Core research experiments (Weeks 3–5)

- define pressure/outcome targets;
- build tracking-only benchmark;
- add pose features;
- blocked evaluation;
- DRS ablation/sensitivity;
- missingness bias.

**Exit:** evidence-backed metric definition and two to four strong findings.

## Phase 6 — DRS v0.x (Week 5)

- select component transforms;
- calibrate/justify weights;
- version config;
- implement quality policy;
- create ADR.

**Exit:** stable `drs_core` suitable for UI.

## Phase 7 — API (Week 6)

- matches/players/frame/window/event endpoints;
- Arrow/JSON payload benchmarks;
- OpenAPI schemas;
- cache strategy.

**Exit:** dashboard can query both matches locally.

## Phase 8 — 2D first (Week 6)

Implement functional 2D tactical view before 3D:

- pitch;
- players/ball;
- selection;
- timeline;
- orientation vectors;
- DRS panel;
- event stream.

**Exit:** complete analytical workflow without 3D risk.

## Phase 9 — 3D digital twin (Weeks 7–8)

- Three.js pitch;
- selected pose skeleton;
- camera presets;
- defender POV;
- quality-aware rendering;
- performance profiling.

**Exit:** mock-up functionality reproduced from real allowed data.

## Phase 10 — Communication layer (Week 9)

- tracking-only vs pose-aware comparison;
- event case-study selector;
- explanatory tooltips;
- final figures;
- export screenshot/report.

## Phase 11 — Reproducibility hardening (Weeks 9–10)

- fresh clone test;
- lockfiles;
- manifests;
- CLI cleanup;
- docs;
- test coverage gaps;
- Windows/macOS/Linux notes where feasible.

## Phase 12 — Competition package (Before deadline)

- select two figures/tables maximum for README;
- reduce README to <=1000 words;
- record <=60-second pitch;
- verify public repo contains no data/secrets;
- run submission checklist;
- tag release.

## Scope-control rule

If behind schedule, cut in this order:

1. advanced pitch-control surface;
2. full-team 3D skeletons;
3. complex ML classifier;
4. decorative animation.

Never cut:

- reproducibility;
- tracking-only benchmark;
- uncertainty/missingness handling;
- source compliance;
- tests for core geometry.
