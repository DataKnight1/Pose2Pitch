# Dashboard Visual Specification

> **Layout superseded (2026-10-10):** the information architecture, layout and motion of
> the product are now specified in `32_INSIGHT_FIRST_EXPERIENCE.md` (Insights · Match
> Studio · Research Lab). The visual-truth rules, null handling and lineage requirements
> below still apply; the full-match workspace described here lives in Research Lab.

This document specifies the dashboard represented by the project mock-up. The UI is intentionally dense but should preserve a clear hierarchy: **match context → reconstructed scene → selected defender → temporal evidence**.

## 1. Global layout

Desktop reference canvas: **1600×1000** or responsive equivalent.  
Theme: dark analytical interface, high contrast, restrained cyan/green/red accents.  
The dashboard supports 375 px, 768 px and desktop widths. On narrow screens,
the match viewer and selected-player panel stack above the roster. Fixed-aspect
canvases must never force horizontal page overflow.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ Header / navigation                                                          │
├──────────────────────────────────────────────────────────────────────────────┤
│ Score + match context + current event                                        │
├───────────────┬─────────────────────────────────────┬────────────────────────┤
│ Roster        │ 3D match reconstruction             │ Selected defender      │
│               │                                     │ pose + orientation     │
│               │                                     │ DRS                    │
├───────────────┴───────────────┬─────────────────────┴────────────────────────┤
│ Pose & biomechanics           │ Temporal / events / pitch control            │
└──────────────────────────────────────────────────────────────────────────────┘
```

## 2. Header

Required:

- project wordmark: `DEFENSIVE TWIN`;
- subtitle: `Reconstructing Defensive Behaviour from Tracking and 3D Pose`;
- source badge: `SkillCorner Open Data`;
- data-availability badge: `2 Pose Games`;
- navigation tabs: Match, Tactical Analysis, Player Analysis, Pose & Biomechanics, Defensive Metrics.

No club logos unless explicit competition clarification permits them. Use metadata-driven kit swatches/shirt glyphs.

## 3. Match status band

Show:

- home team short name + kit colour;
- score;
- away team short name + kit colour;
- period and match clock;
- current dynamic event if available;
- phase of play;
- pressure label;
- EPV delta where applicable;
- time to impact;
- passing-option ease.

### Null handling

A missing field renders `—` with tooltip `Not available for this event`; never substitute a guessed value.

## 4. Left roster panel

Tabs: `Teams`, `Players`.

Player rows:

```text
number | short_name | role acronym | pose status dot
```

Status dot:

- green = pose observed and quality accepted;
- amber = pose observed but low confidence;
- grey = no pose at current timestamp.

Clicking selects the player and centers the analytical overlays.

## 5. Main match view

Tabs:

- `3D Match View`
- `2D Tactical View`
- `Defender POV`

### Required visual layers

1. pitch geometry;
2. player markers at tracking XY;
3. ball position;
4. selected player highlight;
5. selected player's pose skeleton when available;
6. facing-direction vector;
7. vector to ball;
8. vector to nearest/relevant attacker;
9. optional defensive cone / field-of-view proxy;
10. nearest-player distance labels when panel enabled.

### Camera presets

- Broadcast reconstruction: visual only, not intended to match original video camera.
- Tactical top-down.
- Defender POV: camera origin based on selected player's pose/position and facing vector; clearly label as reconstructed perspective.

### Visual truth rules

- Extrapolated XY must have a visually distinct outline from detected XY.
- Missing pose must not be replaced by a plausible animated skeleton.
- Interpolated tracking remains marked as interpolated in tooltip/state.
- Defensive cones are analytic overlays, not claims of literal human visual field.

## 6. Selected-player panel

Header:

- number;
- short name;
- role;
- team;
- neutral silhouette/avatar.

Tabs:

- Overview
- Pose & Orientation
- Defensive Metrics

### Pose & Orientation subpanel

Include:

- 3D skeleton thumbnail, rotatable;
- front/side/back camera quick actions;
- body-facing angle in pitch coordinates;
- angle to ball;
- angle to own goal;
- angle to relevant attacker;
- pose-quality score/label;
- exact underlying joint uncertainty available on hover/detail.

## 7. Defensive Readiness Score panel

Display:

- total score 0–100;
- version, e.g. `DRS v0.2`;
- quality/confidence badge;
- components:
  - positioning;
  - body orientation;
  - stance/readiness;
  - movement readiness;
  - optional context component.

The UI must distinguish `DRS-core` (pose/tracking only) and `DRS-context` if dynamic-event pressure variables are included. Never use a context-enriched score as a predictor of the same context label without leakage controls.

## 8. Pose & Biomechanics panel

Tabs:

- Angles
- Stance
- Movement

Examples:

- left/right knee angle;
- left/right hip angle;
- trunk lean;
- shoulder/hip orientation;
- stance width normalized by leg length;
- velocity/acceleration from tracking.

Do not display medical interpretations.

## 9. Temporal Analysis panel

Window default: previous 30 seconds. For event analysis: default `[-3 s, +3 s]` around event anchor.

Display:

- DRS line;
- component toggle;
- quality/missingness ribbon;
- event markers;
- selected timestamp cursor.

All chart samples derive from materialized analytical tables, not client-side recomputation.

## 10. Match Context / Event Stream

Rows show:

```text
time | event family | short description | possession team | optional contextual values
```

Click seeks timeline.

## 11. Pitch Control & Defensive Space

This panel is optional for MVP. If implemented:

- methodology must be documented;
- output label must say `modelled`/`estimated`;
- no external data;
- colour scale legend required;
- avoid implying a calibrated probability unless the calculation truly produces one.

## 12. Loading, error and missing states

The UI must have explicit states:

- loading preprocessing artifact;
- match not processed;
- pose unavailable at timestamp;
- pose below confidence threshold;
- dynamic-event field not applicable;
- API/data-contract mismatch.

## 13. Accessibility

- Do not encode team or confidence state by colour alone.
- Keyboard: Space play/pause; arrows ±1 frame; Shift+arrows ±1 s. Focused pose
  canvases use arrows for orbit, +/- for zoom and Home for camera reset. Tab groups
  use arrow keys and Home/End. Event rows and player rows are keyboard buttons.
- Tooltips expose exact units and definition IDs.
- Charts have text summary for export/readme screenshots.

## Implemented navigation

Top-level navigation selects relevant panels while keeping match transport
available in every view. Selected-player tabs expose 3D Pose, Orientation and
Defensive Metrics. Biomechanics tabs expose Joint angles and Stance & trunk.
Placeholder Team Shape, Pressure, Team Stats and Defensive Line tabs are omitted
until those analytical views have implementations.

Pose geometry uses locally served Three.js r169, observed joints only, and the
existing pose confidence and uncertainty fields. Front/side/top/3D camera presets,
orbit, zoom and reset act on the visualization without changing metric values.
Missing pose remains visibly unavailable. See the archived [UI repair notes](../archive/UI_REPAIR_NOTES.md).

## Workbench refinement (2026-09-23)

This implemented layout supersedes the original mock-up's header, navigation,
roster and panel-placement proposals above. No API or metric definitions change.

- Compact wordmark/navigation and score band; current-event context lives beside
  the event stream. Optional local logos and player portraits are UI-only.
- Match shows squad, pitch, selected player, context and temporal evidence.
  Tactics expands the pitch. Biomechanics adds joint/stance measurements.
  Players adds match-wide physical review. Physical demand prioritizes the
  review table, retaining selected-player readiness and match playback.
  Source readers has its own workspace.
- Roster search matches authoritative full names, shirt numbers and roles;
  matching is case/accent insensitive and never changes the selected player.
- Pitch focus hides surrounding analysis panels, preserving the current frame
  and camera. Escape, navigation or a match change restores the workspace.
- Direct time entry uses elapsed match `mm:ss`, including minutes beyond 90.
  Invalid seconds and times after the match end are rejected. Existing native
  scrubbing, speed and frame-step controls remain available.
- Physical review supports team/search filters and deterministic descending
  metric or alphabetical sorting. Null values sort last and remain unavailable,
  not zero. Summary totals reflect the filtered rows.
- Distance and high-intensity distance are separate from the experimental
  review index. All returned flags are shown. The medical-prediction disclaimer
  and DRS experimental designation remain visible.
- At narrow widths, review rows become labelled two-column records, with full
  player names and flags; page sections stack without nested cards. Source
  reader iframes retain their existing local responsive adapters.

Verification: `scripts/verify_workspace.py` checks all analysis layouts at 375,
768, 1024, 1440 and 1920 pixels plus search, focus, time entry and review filters.
`scripts/verify_ui.py`, `scripts/verify_team_pose.py` and
`scripts/verify_readers.py` cover existing playback, canvas pixels, pose
continuity and reader workflows.
