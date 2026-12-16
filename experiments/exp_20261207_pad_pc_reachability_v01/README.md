# PAD-PC reachability and visual-access evaluation v01

## Protocol

This exploratory follow-up asks whether the Pose2Pitch directional arrival model
covers the defender's observed endpoint using less pitch area than the
acceleration-conditioned tracking model. Tracking and pose are both predictions
from `pad_pc_v1`. The held-out endpoint comes from exact detected 10 Hz tracking
at 300, 500, 1000, 1500 or 2000 ms after an on-ball engagement anchor. The
one-second endpoint is the principal comparison. Both matches informed previous
research, so this study estimates performance in these matches.

Use the `engagement_start_m3p3` cohort, one anchor per
`(match_id, period, player_id, timestamp_ms)` with lowest event ID in a tie.
Require two complete detected causal XY velocity windows, 400 ms apart, for
acceleration. Require a detected different-team carrier at the same instant.
The pose version uses the latest source sample at or before the anchor, no more
than 39 ms old, with valid resolved facing and sufficient model confidence.
The inferred directional readiness is used when available. Run with the
default 15 cm source-joint error gate. Null pose remains unavailable.

Report observed coverage of the predicted reachable region at the raw horizon
for position, velocity, acceleration-conditioned tracking and pose. Use
identical anchors with all four models and separately record how many exact
tracking outcomes lack usable pose. For each model and horizon, fit the upper
90% observed arrival-time quantile by using the ascending order statistic at
`ceil(0.9 × n)` within the training match. Use that time threshold unchanged in
the other match. Compare held-out coverage and reached area, with the area
estimated on a common 2 m grid inside the pitch and within 24 m of the anchor
along each coordinate axis. A pose region is only regarded as more efficient
in these matches if its held-out coverage is within 5 percentage points of
tracking and its mean area is lower with a paired interval below zero in each
match. Also report raw and calibrated area and coverage separately. Values
beyond the model's six-second support stay censored. Do not rank models on scans
that exceed this computation budget.

Use 1,000 paired resamples of 30-second within-period anchor blocks in each
held-out match. Report data access, prediction and estimation latency and paired
denominators. The endpoint occurred under the player's actual decisions and
context; coverage is a location diagnostic. A field without an observed action
does not offer ball-control ground truth, so no result calibrates PICD,
hypothetical lane interception or a time to an unvisited location.

As a separate one-second secondary analysis, compare tracking-only and
tracking-plus-visual-access containment prediction on identical complete cases.
Use period-aware detected blocker locations and estimated head direction,
including its source-joint error spread. The target is a detected carrier no
more than 3 m from the defender at the horizon with at most 1 m progression
toward the defending goal. The baseline uses carrier distance, defender speed
and defender radial velocity toward the carrier. Add the estimated geometric
access score to the second model. Fit regularized logistic models separately
on each training match. Report cross-match paired log loss as well as Brier
score and ROC-AUC. This estimates an association with later observed
containment and cannot establish gaze, attention or causal effect.

## Reproduce

Build the processed store from verified full competition archives using the
repository's standard pipeline. Execute the clean source revision with
`python scripts/experiments/run_pad_pc_reachability.py --database <db-path>`.
The runner preserves an existing result and records its code revision, inputs,
parameters and aggregate output.
