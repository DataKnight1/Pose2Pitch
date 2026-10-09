# Experimentation Programme

## Objective

Demonstrate whether pose-derived features contribute useful and interpretable defensive information beyond tracking alone, without overstating results from two matches.

## General protocol

Every experiment must define:

- question;
- hypothesis;
- population/unit of analysis;
- allowed input features;
- target/outcome;
- temporal anchor;
- split strategy;
- metrics;
- exclusion/quality rules;
- expected failure modes;
- code/data/metric version;
- result and interpretation.

Use `experiments/TEMPLATE.md`.

## EXP-001 — Data integrity and coverage

**Question:** What fraction of defender-time has usable pose, and how does uncertainty vary by player, period and field region?

Outputs:

- pose coverage rate;
- critical joint coverage;
- uncertainty distributions;
- gap-length distribution;
- detected vs extrapolated tracking overlap.

Purpose: establishes what can be responsibly analysed.

## EXP-002 — Orientation robustness

**Question:** Is the facing-direction method temporally stable and internally consistent?

Checks:

- shoulder vs hip axis agreement;
- temporal angular velocity outliers;
- sign flips;
- relationship to movement direction at high speed;
- sensitivity to uncertainty thresholds.

## EXP-003 — Pose-quality threshold selection

Compare candidate uncertainty/coverage thresholds. Optimize for stability and coverage, not one alone.

Document chosen operating point and alternatives.

## EXP-004 — Does pose add value to pressure analysis?

**Primary competition experiment.**

Compare:

- baseline tracking-only features;
- tracking + orientation;
- tracking + orientation + stance/readiness.

Use event/player windows that avoid temporal leakage. Because there are only two pose matches, prefer blocked evaluation by match/period/event group rather than random frame splits.

Possible outcomes must be derived from permitted data and defined before fitting.

## EXP-005 — DRS ablation

Remove each component and observe:

- relationship with chosen outcomes;
- ranking stability;
- case-study interpretation;
- coverage.

The goal is not merely maximum prediction score; it is to ensure components contribute distinct information.

## EXP-006 — DRS weight sensitivity

Grid or constrained search over plausible weights. Report how player/event rankings change. If rankings are highly unstable, do not present one weighting as authoritative.

## EXP-007 — Event-aligned trajectories

For receptions/pressure events, align defender features on event time and summarize median/quantile trajectories where sample size permits.

Questions:

- does orientation improve before pressure increases?
- does stance change immediately before close-down?
- which components distinguish effective/ineffective cases?

## EXP-008 — Case-study selection

Case studies must be selected by a documented rule, e.g.:

- largest disagreement between tracking-only and pose-aware score;
- high-confidence pose;
- meaningful pressure context;
- minimum temporal coverage.

This avoids cherry-picking only visually dramatic examples.

## EXP-009 — Missingness bias

Check whether usable pose is systematically associated with:

- pitch region;
- team;
- player;
- speed;
- event type;
- camera-visible/detected state.

Any bias must be discussed in the final analysis.

## Statistical/reporting policy

- Report sample sizes.
- Prefer confidence intervals/bootstrap where meaningful.
- Do not claim population-wide causality.
- Use effect size and calibration/interpretability, not only p-values.
- Separate exploratory from confirmatory analysis.
- Keep the two-game limitation explicit.
