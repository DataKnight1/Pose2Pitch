# Risk Register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---:|---:|---|
| R01 | External video/images accidentally used | Medium | Critical | AGENTS rule, asset audit, no URL-based sports imagery |
| R02 | Club logos interpreted as prohibited external data/assets | Medium | High | omit by default; use kit colours; ask organisers |
| R03 | Pose missing for large portions | High | High | coverage experiment; tracking-only fallback; transparent UI |
| R04 | Pose/tracking misalignment | Medium | High | timestamp clock, exact-frame tests, provenance |
| R05 | 180° facing-direction ambiguity | High | High | confidence hierarchy; allow ambiguous/null state |
| R06 | DRS appears more scientifically validated than evidence supports | Medium | High | call it versioned heuristic/metric; ablation; limitations |
| R07 | Data leakage from pressure features into pressure prediction | Medium | High | separate DRS-core/context; feature audits |
| R08 | Two matches insufficient for generalizable ML | High | High | methodology/case-study framing; blocked evaluation; modest claims |
| R09 | Missingness is camera-dependent and biases results | High | High | EXP-009, report coverage by context |
| R10 | Full pose processing exceeds memory | High | Medium | streaming ingest into DuckDB; filter before aggregation (one OOM recorded and fixed, ablation run log) |
| R11 | UI 3D consumes project time | Medium | Medium | 2D MVP first, precompute analytics |
| R12 | High-order kinematics amplify noise | High | Medium | versioned smoothing experiment, outlier controls |
| R13 | Wrong unit/frame interpretation | Medium | High | source registry + contract tests |
| R14 | Raw data accidentally committed | Medium | Critical | `.gitignore`, pre-commit size/data checks |
| R15 | README violates 1000-word / 2-figure limit | Medium | Medium | separate docs; automated/manual release check |
| R16 | Open-source dependency licence conflict | Low | High | dependency licence audit |
| R17 | “Biomechanics” interpreted medically | Medium | Medium | non-medical wording policy. Body-load flags always say that they do not predict an injury (spec 34) |
| R18 | Synthetic broadcast camera mistaken for original camera | Low | Medium | label as reconstruction; no claim to camera match |

## Risk review cadence

Review at:

- end of each major pipeline phase;
- before promoting a metric version;
- before public release;
- after any competition rule clarification.
