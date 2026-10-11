# Glossary

| Term | Meaning |
|---|---|
| Analytics Cup | The SkillCorner competition this project is built for |
| Anchor | A sampled player moment used by the movement experiments |
| Block bootstrap | Confidence intervals that resample whole player × period blocks |
| `case_rule_v1` | The pre-declared rule that decides which engagements may be shown as case studies (pose quality and confidence gates, seeded sample) |
| Cover point | The goal-side point a defender must reach to recover |
| Defensive Twin | The research engine: pipeline, store, models and experiments |
| Derived table | A versioned table computed from the store with recorded lineage |
| Detected / extrapolated | Tracking marks a player detected when the camera sees them; otherwise the position is extrapolated. Pose exists only for detected players |
| DRS | Defensive Readiness Score: an EXPERIMENTAL heuristic of how prepared a defender is; `DRS-core` uses tracking and pose only |
| DRD | Defensive recovery debt: extra time to the cover point once body orientation is counted |
| Episode | One defensive engagement shown in Match Studio |
| Evidence run | An experiment run on a clean commit with the full pose archives; the only runs cited as evidence |
| `facing_v2` | The torso-facing resolver: labelled left/right joints checked against the head; unresolved when the signals disagree |
| Held-out match | The match a model was not trained on; every result is reported on it |
| `insight_rule_v2` | The rule that chooses the Insights pose moments: the same representative case studies as the reports |
| Lineage | Where a value comes from: SOURCE, NORMALIZED, DERIVED or EXPERIMENTAL |
| `p90_mae_cm` | SkillCorner's per-joint error estimate for pose, used by the quality gates |
| Playback clock | A monotonic clock across both halves, used only for display (ADR-0004) |
| Pose status | Per match: `full` (full archive), `sample` (official one-phase sample), `unavailable` |
| Pre-registration | Hypotheses and success criteria committed before the results exist |
| Reachability | Where a player can get to within a time horizon |
| Smoke run | A pipeline test run on partial data, marked `not_evidence` and never cited |
| Store contract v2 | The guarantees of the processed DuckDB store (period-aware keys, missing stays missing, full pose, lineage) |

Fuller definitions: [spec 21](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/21_DEFINITIONS.md).
