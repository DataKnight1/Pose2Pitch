# Step-by-Step Implementation Roadmap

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
