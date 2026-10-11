# Defensive Metrics Specification

## Design principle

Metrics must be **interpretable**, **confidence-aware**, and explicit about whether they are measurements, modelled values or heuristics.

## 1. Relevant attacker

The “relevant attacker” cannot be an unexplained nearest-player shortcut in all situations.

MVP selection policy:

1. if dynamic event identifies the player in possession, use that player for pressure-related analysis;
2. otherwise use nearest opposing outfield player within configurable radius;
3. store `relevant_attacker_rule` and selected ID;
4. do not select goalkeeper unless context calls for it.

Future versions can model passing threats separately.

## 2. Goal-side indicator

A defender is approximately goal-side of an attacker if the defender projects between attacker and own-goal target along the goal direction within a configurable lateral tolerance.

Store a continuous projection metric plus any binary flag. Do not rely only on a boolean.

## 3. Positioning score

Initial heuristic component, normalized 0–100. Candidate inputs:

- distance to relevant attacker;
- goal-side geometry;
- distance to ball carrier where role/context appropriate;
- alignment with defensive line/team shape.

The weights must be learned/calibrated or justified experimentally; no claim of universal optimal positioning.

## 4. Orientation score

Core novelty.

Inputs can include:

- facing alignment to ball;
- facing alignment to attacker;
- facing alignment to own goal / ability to see both ball and threat;
- shoulder/hip agreement;
- orientation confidence.

A simple transparent starting transform for angular error `α`:

\[
s(\alpha)=100\max(0, 1-\alpha/\alpha_{max})
\]

where `α_max` is experiment-configured. Alternative circular/cosine transforms should be compared.

## 5. Stance/readiness score

Potential inputs:

- normalized stance width;
- knee-flexion proxies;
- trunk posture;
- bilateral symmetry only as a movement descriptor, not a health judgement.

The score should be contextual: “defensive set” has no universal single pose. The MVP may therefore use stance as a small component until evidence supports stronger weighting.

## 6. Movement-readiness score

Potential inputs:

- speed;
- acceleration;
- movement direction relative to relevant threat;
- recent change-of-direction;
- ability to close/recover based on geometry.

Avoid double-counting the same velocity signal in positioning and movement components.

## 7. Defensive Readiness Score

### DRS-core

Uses tracking + pose only:

\[
DRS_{core}=w_P P+w_O O+w_S S+w_M M
\]

with `w` summing to 1.

### DRS-context

May include allowed contextual event features:

\[
DRS_{context}=w_P P+w_O O+w_S S+w_M M+w_C C
\]

Do not use `DRS-context` to “predict” a target that directly contains the same SkillCorner pressure/context input; that would be leakage.

### Version zero starting weights

Do **not** hard-code these as final truth. A reasonable experiment seed is:

```text
P 0.30
O 0.35
S 0.15
M 0.20
```

These exist to make the first dashboard executable. Final weights require ablation/sensitivity evidence and must be versioned.

## 8. Confidence-adjusted display

Keep score and confidence separate. Do not simply multiply the DRS by confidence because that changes semantic meaning.

Display:

```text
DRS-core: 82 / 100
Quality: High
Pose coverage: 94%
Orientation confidence: 0.91
```

If a required component is missing, either:

- compute a specifically named partial score with re-normalized weights, or
- return `null`.

Never silently reweight.

## 9. Pressure effectiveness outcome candidates

For experiments, use allowed dataset-derived outcomes such as:

- change in overall pressure label;
- time-to-impact change;
- forced backward/lateral progression proxy from tracking/events;
- possession outcome / EPV change where appropriate and non-leaky.

Each target requires a precise definition and temporal anchor.

## 10. Tracking-only benchmark

Every pose-value claim needs a benchmark with no pose features. Examples:

```text
Model A: XY + speed + distance + event context
Model B: Model A + orientation + stance + pose quality
```

Compare using identical splits/windows.

## 11. Metric governance

Metric version changes when:

- formula changes;
- weights change;
- quality threshold changes materially;
- target/relevant-attacker policy changes;
- smoothing materially changes feature semantics.

Pure UI formatting changes do not change metric version.

## Implemented DRS version drs_v0_3 (2026-10-10, EXPERIMENTAL)

Changes from v0.1/v0.2 (which violated §8):

- `pose_confidence` is no longer a weighted component. Confidence is returned in
  `quality` (`orientation_confidence`, `pose_confidence`, `facing_status`).
- If any core component is null, `score` is null. A re-normalized value is returned
  only as `partial_score` with `missing_components`.
- Core weights are the §7 experiment seed: P 0.30, O 0.35, S 0.15, M 0.20.
  Context weights: P 0.25, O 0.30, S 0.10, M 0.15, event pressure 0.20.
  Neither set is validated.
- The orientation component uses alignment between the **resolved** facing
  (facing_v2) and the ball bearing; when facing is not resolved the component is null.
  The previous ball-proximity resolver made this component circular.
- Own goal, goal-side geometry and goal bearings use the period-specific attacking
  direction from `home_team_side` (the previous fixed home goal at −x was wrong for
  one half of each match).
- The player timeline's `readiness` is now the stance component only (alias
  `stance_score`); confidence is plotted separately, not averaged in.

No empirical evaluation of DRS exists yet: EXP-004, EXP-005 and EXP-006 (spec 10) have not
been run.
