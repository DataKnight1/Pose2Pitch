# Project Charter

## Mission

Build an open-source, reproducible **3D defensive analytics digital twin** from SkillCorner competition data. The application reconstructs pose-enabled football sequences and quantifies defensive behaviour using 3D pose, tracking and context.

## Primary question

**What additional defensive information does 3D body pose provide beyond XY tracking?**

## Supporting questions

- Is a defender facing the relevant danger even when their XY position is nominally correct?
- Does body orientation improve explanation or prediction of pressure outcomes compared with tracking-only features?
- Can stance and orientation produce an interpretable defensive-readiness measure?
- How does readiness change in the seconds around receptions, pressures, passes, carries and defensive actions?
- Which visual representation best helps an analyst understand these measurements?

## In scope

- The two pose-enabled SkillCorner A-League matches.
- Match metadata, player line-ups, team kit colours, tracking, ball tracking, possession, dynamic events, phases of play and body pose supplied by SkillCorner.
- 3D synthetic match reconstruction.
- Pose-derived geometry and confidence-aware metrics.
- Defensive event windows and case studies.
- Tracking-only vs tracking+pose comparison.
- Local/API-backed interactive dashboard.
- Reusable open-source Python package components.

## Out of scope

- Broadcast-video playback or computer vision on external video.
- Scraped player photos, commercial club logos or stadium imagery.
- Injury prediction, diagnosis or medical risk classification. Deterministic
  potential-risk action flags are in scope ([spec 34](34_MATCH_LAYERS.md)).
- A universal model claimed to generalise across leagues from only two pose matches.
- Proprietary BI tooling.
- Real-time production inference.
- Betting recommendations.

## Success criteria

### Analytical

1. Pose orientation is computed with explicit uncertainty and quality gates.
2. At least one pre-registered experiment directly compares tracking-only and tracking+pose features.
3. Derived metrics are interpretable and unit-tested.
4. Case-study moments are selected by transparent criteria, not only visual appeal.

### Product

1. A user can load either pose-enabled match.
2. A user can play/scrub a reconstruction and select a player.
3. The UI shows current pose/orientation, relevant distances, event context and metric confidence.
4. UI remains useful when pose is unavailable.
5. All visible metrics can be traced to documentation.

### Open source

1. Clean-environment setup is documented.
2. Data download/verification uses official SkillCorner resources.
3. No competition data is committed.
4. Tests run without proprietary software.
5. Architecture permits future pose-enabled matches without match-specific code.

## Evaluation philosophy

The project is not judged by visual complexity alone. The reconstruction exists to make an analytical method understandable. Prefer a smaller number of defensible metrics and compelling evidence over a large menu of weakly justified outputs.
