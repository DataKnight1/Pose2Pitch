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

## As built: post-match reports (post_match_report_v1, 2026-10-10)

`python scripts/build_reports.py` writes `artifacts/reports/<match_id>/post_match_report.{json,md}`.
`GET /api/matches/{id}/report` returns the same JSON. Implementation: `app/reports.py`.

- **Sections:** data coverage (descriptive claims with context), held-out results where
  this match is the test match (comparative predictive, with n, split, baseline, metric
  version, CI and commit), blocked questions stated as "no claim", case studies,
  limitations (the list above plus reachability/facing caveats), and "not claimed".
- **Labels:** every value is `observed` (tracking/events), `estimated` (pose-derived) or
  `model` (reachability). The generator never produces perception, intent or
  correctness wording. A test scans the output for it.
- **Lineage:** source hashes and upstream revision, pose status, derived-table versions
  and fingerprints, and the code commit with its dirty flag.

### Case-study selection rule (case_rule_v1, pre-declared)

1. Candidates: every `on_ball_engagement` anchor (`event_window` rule
   `engagement_start_m3p3`).
2. Eligibility is checked in this order, and the first failure is recorded:
   - the carrier is known (`player_in_possession_id`);
   - engager and carrier are in tracking and both are **detected** at the anchor frame;
   - they are at most 10 m apart;
   - the engager has a pose observation within ±20 ms of the 10 Hz anchor (nearest 25 Hz
     observation; explicit rate conversion);
   - the observation has joints;
   - facing_v2 is resolved;
   - orientation confidence is ≥ 80;
   - the worst core-joint p90 is ≤ 10 cm;
   - a complete causal velocity window exists.
3. Selection:
   - **representative**: up to 3 eligible cases sampled with seed 20261010;
   - **illustrative**: the eligible case with the largest model recovery debt (DRD,
     spec 31), labelled as chosen to illustrate the model, not as typical.
4. The full funnel (count per exclusion reason) is always reported. If nothing is
   eligible, no case is shown. The rule is never relaxed after seeing the data. A
   changed rule needs a new version.

Status (2026-10-10): with only the official pose sample available, match 1925299 has
936 anchors and 0 eligible; the 2 anchors inside the sample fail the 10 cm uncertainty
gate. Match 1996435 has no pose, so case studies are unavailable.
