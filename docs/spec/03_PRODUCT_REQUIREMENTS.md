# Product Requirements Document

## Product name

**Defensive Twin**

## Primary user

Football performance/tactical analyst who wants to understand defensive behaviour around important match moments using tracking and 3D pose.

## Secondary users

- defensive coach;
- sports scientist interested in movement context (non-medical use);
- football analytics researcher;
- open-source developer extending pose analytics.

## Jobs to be done

1. **Reconstruct a moment:** “Show me where everyone was and how the selected defender was oriented.”
2. **Explain pressure:** “Was the defender close enough, correctly oriented and movement-ready when pressure developed?”
3. **Compare information layers:** “What does pose add that XY tracking would miss?”
4. **Review progression:** “How did readiness/orientation change in the seconds before and after an event?”
5. **Audit confidence:** “How reliable is this pose estimate?”

## Functional requirements

### Match selection

- Load either pose-enabled match by ID.
- Show fixture, score, period and available data layers.
- Do not require video.

### Timeline

- Play/pause synthetic reconstruction.
- Scrub to timestamp.
- Jump to dynamic events / selected defensive windows.
- Indicate pose-available and pose-missing intervals.

### 3D match reconstruction

- Render pitch, players, ball and selected skeleton.
- Team appearance derived from match metadata kit colours.
- Support broadcast-like, tactical top-down and defender-oriented camera presets.
- Render observed pose only when quality gate passes.
- Do not visually imply exact body pose when it is unavailable.

### Player inspection

- Select player from pitch or roster.
- Show player name, number, role and team.
- Show current XY, velocity, distance to ball/goal/nearest attacker, detection state.
- Show body orientation, pose confidence, knee/hip/torso features when available.

### Defensive analytics

- Defensive Readiness Score (DRS) with decomposed components.
- Orientation relative to ball, goal and relevant attacker.
- Stance/readiness indicators.
- Time series over configurable window.
- Event context and pressure/context fields.
- Compare tracking-only and pose-aware variants where supported.

### Team context

- Defensive line / team-shape context.
- Optional pitch-control/space layer only when derivation is fully documented.
- Avoid presenting heuristic zones as ground truth.

## Non-functional requirements

- Local-first and reproducible.
- Initial dashboard load target: <5 s after pre-processing on a typical developer laptop.
- Playback target: stable 25 fps visual updates using precomputed/streamed frames, not recomputation of heavy features on every render.
- API response payloads should be bounded and paginated/windowed.
- No dependency on external internet at run time after data is downloaded.
- Accessibility: keyboard timeline controls, sufficient contrast, text alternatives for colour-coded state.

## Key user story

> As an analyst, I choose a defensive event, inspect the selected defender 2 seconds before the event, and see that their position appears acceptable in XY but their hips/shoulders are facing away from the ball. The dashboard shows the body-orientation penalty inside the DRS, the pose confidence, and a tracking-only vs pose-aware comparison so I can understand why the pose layer changes the interpretation.

## Acceptance statement

The dashboard is a **decision-support and research visualisation**. It must not claim to identify objectively “correct” football decisions unless the project has a defined, validated outcome label supporting that claim.
