# Task-based UX evaluation (ux_v2)

**Status: protocol ready; human sessions not yet conducted.** No usability claim beyond the
automated proxy below is made until at least five unfamiliar analysts have completed it.
Record each session in the table at the end; do not edit the protocol after the first
session (version it instead).

## Question

Can an analyst who has never seen Pose2Pitch find a meaningful episode, understand the
tracking-only vs body-pose comparison, and inspect the evidence, **without reading the
technical documentation**?

## Participants

5–8 people who analyse football data (analysts, scouts, data scientists), none involved
in the project. No briefing beyond: "This is a tool for studying defending with tracking
and body-pose data. Think aloud."

## Tasks (start at `#/insights`, desktop 1440 px; repeat T1–T3 on a phone for two participants)

| # | Task (read to the participant) | Success criterion | Max time |
|---|---|---|---|
| T1 | "Find a moment where the defender's body position could matter, and open it." | Reaches a Match Studio episode with measured pose | 2 min |
| T2 | "In your own words: what happened, and what did the defender have to deal with?" | Mentions the engagement, the carrier and the outcome (e.g. the shot); mentions cover/space or options | 3 min |
| T3 | "What does the body pose change, according to the model, and how big is it?" | States the tracking-only vs with-orientation difference (e.g. +0.26 s) and the moment it applies | 3 min |
| T4 | "How much would you trust that? Why?" | Mentions at least two of: inspection only / below case-study gate, uncalibrated turn model, ablation not run, only two matches | 2 min |
| T5 | "Show me where these numbers come from, and open the same moment in the full replay." | Opens Evidence, names one version or source, reaches Research Lab with the same player selected | 3 min |
| T6 | "Find a moment without pose data. What can you still learn from it?" | Opens a tracking-only episode and names at least one XY quantity | 2 min |

## Measures

- Task success (yes / partial / no) and time on task.
- Misinterpretations, verbatim. **Critical errors**: the participant concludes that pose
  *improves* prediction, that a decision was good/bad/wrong, or that a hypothetical option
  was a missed chance. Any critical error by two or more participants blocks acceptance.
- SEQ (single ease question, 1–7) after each task; overall SUS.
- Controls the participant could not find (layer mode, timeline, 3D pose, picker).

## Acceptance

All of: ≥ 80 % success on T1, T3, T5; ≥ 60 % on T2, T4, T6; median SEQ ≥ 5; no repeated
critical error; findings recorded and either fixed or explicitly deferred.

## Automated proxy (not a substitute)

`python scripts/verify_ux.py --url http://127.0.0.1:8000` scripts the same path a
successful participant would take and fails if any step is missing or misleading text is
absent (comparison values, research status, evidence lineage, Lab hand-off, tracking-only
state, no autoplay under reduced motion, layouts at 1440/768/375). Its last report is
`artifacts/ui/ux_v2/report.json`; curated screenshots are in the same folder.

## Sessions

| Date | Participant profile | T1 | T2 | T3 | T4 | T5 | T6 | SEQ (median) | Critical errors | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | — | — | — | not yet conducted |
