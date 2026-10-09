# Analytical Reporting and Claim Policy

## Claim ladder

Use the strongest wording supported by evidence—no stronger.

### Descriptive

“Pose is available for X% of eligible defender-frames in the analysed matches.”

### Associational

“Lower orientation error is associated with Y in these two matches.”

### Comparative predictive

“Adding pose features improves held-out metric Z versus the tracking-only baseline under the specified split.”

### Causal / universal

Avoid unless a design genuinely supports it. Two observational matches do not justify “correct defensive technique causes…”.

## Required context for headline results

- match IDs;
- sample size;
- inclusion criteria;
- quality threshold;
- baseline;
- split/evaluation method;
- metric version;
- uncertainty/interval where appropriate.

## Visuals

Every competition-facing chart/table must answer one question. Avoid decorative dashboards as the only evidence.

Strong candidate figure 1:

**Tracking-only vs tracking+pose performance / explanatory gain.**

Strong candidate figure 2:

**One high-confidence event reconstruction showing the same defender's XY position and body orientation contribution.**

## Case study language

Good:

> “At this moment, the defender is 3.8 m from the ball carrier but faces 78° away from the ball; DRS-core penalizes orientation despite acceptable proximity.”

Avoid:

> “The defender made the wrong decision.”

unless “wrong” has an independent, defensible target/annotation.

## Limitations block

Final submission should explicitly mention:

- only two pose-enabled games;
- pose only for detected players and substantial missingness;
- pose/tracking are generated separately and may be slightly misaligned;
- pose uncertainty varies by joint/frame;
- DRS is a project-defined metric, not an industry ground truth;
- synthetic reconstruction is not source video.
