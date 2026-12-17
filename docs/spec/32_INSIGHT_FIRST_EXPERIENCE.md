# Insight-First Experience (one match page)

Supersedes the layout parts of `04_DASHBOARD_VISUAL_SPEC.md`. That document's visual-truth
and null rules still apply. The match page, its layers and the design system follow
[ADR-0011](adr/0011-one-match-page-with-layers.md). The unfamiliar-analyst evaluation is
tracked in P5-04.

**Principle: insight first, evidence second, tools third.** The analyst should be able
to answer, for one moment, without reading documentation:

1. What happened on the pitch? (observed)
2. What tactical opportunity or constraint existed? (observed + model)
3. What does the player's measured body configuration change in the model? (model)
4. What happened next? (observed)
5. How reliable is the conclusion? (quality, lineage, research status)

## 1. Information architecture

Match owns playback and the current player. The rail (menu on phones) offers Replay
& pose, Defensive Twin, Physical demands, Models & evidence and a source table icon.
The last four open over the paused pitch. Close a sheet to keep the original selection,
or use its explicit pitch action to transfer the chosen sample. The Twin inspector
supports the full situation browser and model filters. The Player drawer can instead
inspect a compact grid on the paused playhead. Duels remain in Live data.

The default URL automatically descends into Match. Explicit deep links skip the opening
animation. The legacy analysis URLs remain available for saved links and Studio context.

| Route | Destination | Purpose |
|---|---|---|
| `#/insights` | **Introduction** | Manual cover replay and match picker |
| `#/arena[?match=&period=&t=&player=&camera=&layer=&relief=]` | **Match** | The same page, at the pitch. `camera` is `chase`, `player` or `map` (broadcast is the default), `layer` is `threat` or `space`, `relief=1` is the 3D form |
| `#/studio/{match_id}/{episode_id}[/{step}][?t=]` | **Duels** (Match Studio) | One tactical episode with a 2D pitch, synchronized playback and three tabs (The play, Cover & turn, Evidence). An explicit `t` opens at the selected time with playback paused. |
| `#/lab/{section}[?match=&clock=&player=]` | **Detailed tools** | `replay` (3D/2D/POV and pose), `tracking` (frame-level tracking), `events` (Dynamic Events), `demand` (physical demand), `models` (provenance and experiments) |

Rules:

- Defensive Twin (`#/twin`, spec 33) and Data Explorer (`#/data`) retain period-aware links.
- Every Studio element that has a deeper tool links to it with the same match, playback
  clock and player (`Open in Research Lab`).
- Previous and next stay within the current match. The episode browser allows an
  explicit match change, name search and filters, with 30 results per page.
- Studio-to-Lab links carry the originating step and period-local playhead as well
  as the full-match playback clock. Lab tabs carry that origin forward.
- The legacy workspace is lazy-loaded the first time `#/lab/replay` opens.
- `#/lab/readers` resolves to Tracking for older links. Tracking and Events share
  the Lab navigation and preserve Studio return context. See [spec 29](29_MATCH_DATA_PAGES.md).

## 2. Episodes (episode_v1)

An **episode** is a Dynamic Events `on_ball_engagement` anchor (`event_window` rule
`engagement_start_m3p3`) with its engager (focal defender) and the ball carrier
(`player_in_possession_id`, SOURCE).

- **Window:** `[anchor − 3 s, min(max(event end, anchor + 3 s) + 1.5 s, anchor + 12 s)]`,
  clipped to the period's tracking bounds. Never crosses a period. ≤ 15 s (≤ 150
  tracking frames).
- **Frames:** SOURCE tracking at 10 Hz (`tracking_players`, `tracking_ball`), with the
  `is_detected` flag per player. Velocities are causal (`player_kinematics_10hz`,
  kinematics_v1).
- **Pose join:** the focal players' `pose_features_25hz` observation nearest to each
  10 Hz frame within **±20 ms** in the same period (explicit rate conversion, ADR-0001),
  otherwise missing. Never interpolated or held.
- **Pose status** of the episode (exactly one):
  - `case_eligible` — passes `case_rule_v1` (spec 27): may be cited as a case study;
  - `inspectable` — measured pose with resolved facing exists, but the anchor fails a
    case_rule_v1 gate (the reason and the measured value are returned): the pose-model
    comparison may be **shown for inspection only, never cited as evidence**;
  - `unavailable` — no usable pose; the Studio explains what XY still shows.
- **Per-frame model series** for the focal defender (all EXPERIMENTAL, spec 31):
  - XY reachable disks at 0.5 / 1.0 / 1.5 s (reach_xy_v1; 1.0 s is the calibrated
    horizon);
  - pose-conditioned 1.0 s boundary (reach_pose_v1 `additive_turn`, 36 rays from the
    XY disk centre) only when facing_v2 is resolved at that frame;
  - goal-side cover point (2 m from the carrier toward the defended goal), `T_xy` to it,
    `T_pose` to it and `DRD = T_pose − T_xy` (tactical_metrics_v1);
  - measured torso facing, head direction, orientation confidence and worst core-joint
    p90 error (`pose_features_v1`, facing_v2).
- **Options:** passing options (opportunities_v1, XY) of the player in possession every
  0.5 s. The holder is the Dynamic Events `player_possession` interval containing the
  instant (SOURCE), else the tracking possession player; with no holder (ball in flight)
  no options are computed. These are the in-possession team's options: the defender faces
  them as constraints; they are never presented as options or intentions of a player.
  Computed in one batch (`passing_options_many`, identical to per-instant evaluation).
- **Events:** every Dynamic Event (except `passing_option`) intersecting the window and
  up to 5 s after it, for timeline annotations and "what happened next" (SOURCE).
- **Quality:** facing coverage in the window, median worst core p90, pose offsets,
  detection share, the case_rule_v1 outcome for this anchor, and the reach_xy_v1
  held-out coverage for this match (experiment record).
- **Narrative:** deterministic text per step, generated server-side
  (`app/episodes.py::narrate`). Every sentence carries a claim level (`observed`,
  `estimated`, `model`, `status`). Forbidden wording: perception or intent ("saw",
  "noticed"), judgement ("wrong", "mistake", "good/bad decision", "should have",
  "missed"), causation ("caused", "because of"). A test scans the output.

### Narrative contract per step

| Step | Question | May contain |
|---|---|---|
| Observe | What happened on the pitch? | observed positions, distances, speeds, events, outcome |
| Understand | What constraint or opportunity existed? | carrier options (model), cover point and goal-side geometry (derived) |
| Compare | What does body configuration change in the model? | `T_xy` vs `T_pose`, DRD, reach disk vs pose boundary, with research status |
| Explain | Why might this matter, and how far can we trust it? | plain-English interpretation, what happened next, limitations |
| Evidence | Where does each value come from? | lineage, versions, parameters, gates, funnel, raw event fields |

The Compare step must always state that reach_pose_v1 turn parameters are uncalibrated
and the status of the pre-registered pose ablation
(`exp_20261010_pose_reachability_ablation_v01`): its recorded held-out summary once an
evidence run exists, otherwise that it has not run. No claim is made that pose improves
prediction. If pose is unavailable, Compare
states this and shows the XY-only quantities.

## 3. Insights (insights_v1)

Insights are generated deterministically from committed experiment records, the
processed store and the case-study rule. Curation rule `insight_rule_v2`
(`insight_rule_v1` listed every pose-inspectable episode; with the full archives that
is about 850 per match, so v2 bounds item 3 with the pre-declared case-study rule):

1. **Research question** (always first): "Does body pose add to XY tracking?" with its
   status from the committed experiment record: `pre_registered_blocked` until a
   completed, clean evidence run of `exp_20261010_pose_reachability_ablation_v01`
   exists, then `evidence_recorded` with the recorded S1–S3 verdict and the per-match
   held-out differences and CIs read from its `metrics.json`
   (`app/reports.py::pose_experiment_status`). Smoke or dirty runs never change it.
2. **Validated XY baselines:** one card per completed, clean, non-superseded experiment
   with held-out results (reach_xy, pass choice), with n, split, baseline and CI.
3. **Pose episodes, per match** (`app/insights.py::pose_episodes`):
   - if any engagement meets `case_rule_v1`, the **representative case studies**
     (`n_representative = 3` drawn with seed `20261010`, `reports.representative_sample`).
     These are the same engagements as the post-match report's representative cases;
   - otherwise, the earliest three `inspectable` episodes (inspection only).

   Both are ordered by playback clock, and neither is ranked by outcome. The caption
   under them states which case applies. It also says "the only processed pose window"
   when no match has the full archive.
4. **XY episodes that led to a shot:** engagement episodes with `lead_to_shot` (SOURCE),
   one per attack (an episode is kept only if it is ≥ 60 s of playback clock after the
   previously kept one in the same period), up to 3 per match, earliest first (no
   outcome-based ranking beyond this filter).
5. **Data coverage:** pose coverage per match and the case-study funnel.

Each card has: `headline` (a question or descriptive statement), `observed`, `estimate`,
`baseline` (or `null`), `why_it_matters`, `status` (`validated_internal`,
`pre_registered_blocked`, `evidence_recorded`, `experimental`, `inspection_only`, `descriptive`),
`model_versions`, `lineage`, `uncertainty`, `limitations`, `links[]` (Studio/Lab hash
routes) and an optional `preview` (episode id for a pitch thumbnail).

## 4. Design system (ds_v2)

Tokens live in `web/css/tokens.css`; components never use raw colours.

- **Brand:** the symbol is a pitch seen from above that forms a P, with the ball on the
  centre spot. Files are in `web/assets/brand/`: symbol, wordmark for light and dark
  grounds, two single-colour versions and the app icon.
- **Surfaces:** pitch greens, `--bg #062019` to `--surface-3 #184a3b`. Text is chalk:
  `--text #f4f6ec` (15.7:1 on the background), `--text-2` (11:1), `--text-3` (7.4:1).
  Yellow `--accent #ffd23f` marks the current place and the main action.
- **Semantic colours (never team colours):**
  - `--observed #f4f6ec`: what was measured;
  - `--xy #4cc9f0`: tracking-only baseline;
  - `--pose #c39bff`: pose-conditioned estimate;
  - `--feasible #5fd68b` / `--infeasible #ff7d6e`: model option feasibility;
  - `--caution #ffb84d`: quality warnings, experimental status;
  - `--event #ffffff`: event annotations;
  - `--elevated #ffd23f` / `--risk #ff5a47`: body load, on limbs, their labels and their list.
- **Teams:** kit colours (SOURCE) on the pitch only, with a dark outline so white and
  bright kits stay legible; never used for analytical overlays.
- **Pitch orientation:** every 2D pitch view (Match Studio, Insights previews, the Lab's
  2D pitch and space proxy, the Analysis tab) draws SkillCorner pitch coordinates with
  +x to the right and +y up, so a player is on the same side in every view; the 3D view
  agrees (pitch y maps to Three.js −z, seen from the +z side). Display only: the data
  are unchanged. Decided by the owner on 2026-10-11 (issue #10) and checked by
  `tests/test_pitch_axes.py`.
- **Status chips:** `OBSERVED`, `DERIVED`, `MODEL · EXPERIMENTAL`, `VALIDATED (internal)`,
  `BLOCKED`, `INSPECTION ONLY`. DRS always carries `EXPERIMENTAL`.
- **Type:** Archivo, one self-hosted variable font, wide for headlines and normal for
  reading. Tabular numerals for values. **Spacing:** 4-px scale (4, 8, 12, 16, 24, 32, 48). **Radius:** 6/10 px.
- **Progressive disclosure:** formulas, versions and parameters sit in `<details>`;
  quality and status are never hidden.
- **Responsive:** 1440 px (pitch + narrative side by side, pitch ≥ 820 px wide),
  768 px (stacked, pitch full width), 375 px (pitch full width, steps as a scrollable
  segmented control, no horizontal page scroll).

### Match page

- **Cover.** The real match is the opening image, seen from outside the stadium, with the
  title and match choice in front. The stands, title and pitch move at different depths.
  Enter the match skips ahead. Reduced motion skips the flight. Findings open from Models & evidence.
- **Entry.** Choosing a match lands on the pitch in play, shortly before the first
  engagement that can be inspected. A linked sample (`period` and `t`) opens paused at
  exactly that sample. Reduced motion always opens paused.
- **Layers.** A side menu chooses what the pitch shows: grass, expected threat (xT) or
  space control, as flat squares or as 3D columns that move with the play. Body load and
  names are switches. A legend names the colours and the model. Definitions, missing
  data and limits: [spec 34](34_MATCH_LAYERS.md).
- **Body load.** The limb that carries a demanding action turns yellow (elevated) or red
  (high), on the player and in the list. The list opens each moment. The panel says that
  the flag does not predict an injury.
- **Live data.** A drawer that collapses. Its Match, Player and Body load tabs count only
  what has happened up to the playhead, and update while the match plays.
- **Cameras.** Broadcast is the default. Chase stands behind the selected player and Player
  view sits at 1.65 m. Both turn to the ball for viewing and say so on screen. Orbit is
  free and 2D is the overhead map. Dragging the pitch releases the camera to Orbit.
  Clicking a player selects that player and keeps the camera.
- **Missing data.** Without a ball position the readout says "Ball not tracked". Players
  without a pose stay as ground markers. A moment without tracking says so and points to
  Next duel. Nothing is held or extended across a gap.
- **Keyboard.** Space plays or pauses. ← and → step one tracking sample, or 1 s with
  Shift. F toggles full screen. In Orbit the focused pitch uses the arrows to turn, and
  Home restores the camera. Menus, tabs and sliders keep their own keys.
- **Fallbacks.** Without WebGL the 2D map takes over and the 3D cameras are disabled; the
  layers draw on the map. Requests that fail, or do not answer within 20 s, show one
  Retry. The headset button appears only when the browser reports an immersive session.
- **Cost.** The 3D view stops drawing when it is off screen or the tab is hidden, and
  lowers its resolution on a computer that draws slowly.

### Findings and analysis tools

- The findings lead with the recorded result and its evidence status. Definitions,
  uncertainty and model versions open on demand. The curated episode preview identifies
  the focal defender and carrier and keeps tracking extrapolation visible.
- On narrow screens the Research Lab Models tables scroll in their own
  containers. The page title, headings, model controls and findings reflow.
- Match Studio puts transport directly under the pitch on phones. Key moments
  remain visible in every analysis step. A jump to the largest modelled pose
  effect uses the bundle's `peak_orientation` timestamp. Observed events outside
  the episode window remain in the narrative.
- Share moment opens a read-only copyable link with the current analysis step and
  the rounded period-local playhead `t` in milliseconds. The episode identifies
  the period. Valid time values are clamped to the episode window. A link with an
  explicit time opens paused. Links without `t` use the normal step focus.
- The episode browser distinguishes case-study, inspection-only and tracking-only
  episodes. It has loading, unavailable, retry, empty and page-end states.
- The Studio offers the full-match Lab replay link from every step. The Lab keeps
  the originating step and time as the analyst switches tabs. Its return link opens
  the originating step at the same playhead.

## 5. Motion (motion_v1)

Motion explains; it never invents.

- Player and ball positions animate only between consecutive 10 Hz frames ≤ 200 ms
  apart (display-only linear blend); longer gaps break the trail and the marker is drawn
  at the last frame with the extrapolated style.
- Extrapolated (not detected) players have a dashed outline (visual-truth rule).
- Trails: last 2 s of tracked positions for focal players and the ball.
- Reach: XY rings grow from 0 to their radius on entering Compare (600 ms ease-out);
  the 1.0 s ring then morphs radially into the pose-conditioned boundary (800 ms). The
  analyst can replay the morph and toggle `Tracking only` / `Body-aware` / `Both`.
- Facing: torso wedge and head tick are drawn from the measured observation for the
  displayed frame only; without one they fade out and a `no measured pose` tag appears.
- Lanes draw progressively (dash offset) when Understand opens; feasibility colour is
  fixed by the model output at that instant.
- Event annotations fade in over the 250 ms before their timestamp (so a step focused on
  the event shows it), persist 1.6 s and avoid the name labels.
- In Compare the camera frames the defender, carrier, cover point and reach regions at the
  focus time; the turn the model charges (torso facing → cover-point direction) is drawn
  as an arc with its angle, and the area reachable in 1 s by tracking only but not with
  the measured orientation is hatched.
- Overlays are cleared synchronously on episode change; a new episode's overlays draw
  only after its bundle arrives (request token guard), so no stale model state flashes.
- **Reduced motion** (`prefers-reduced-motion: reduce` or the in-app toggle): no
  tweening, no autoplay, rings and boundaries shown in their final state, trails static.
- Budget: one bundle request per episode; the render loop does no network I/O; target
  60 fps at 1440 px on a laptop, never below 25 fps.

## 6. API (additive, schema_version 1.1)

| Endpoint | Returns |
|---|---|
| `GET /api/matches/{id}/episodes` | `episode_list_v1`: rule, funnel, `episodes[]` (id, period, clocks, defender, carrier, subtype, distance, pose status + reason, outcome) |
| `GET /api/matches/{id}/episodes/{episode_id}` | `episode_v1` bundle (section 2) |
| `GET /api/matches/{id}/episodes/{episode_id}/pose?player_id=` | measured skeletons of one player in the episode window (for the 3D inspector) |
| `GET /api/insights` | `insights_v1` cards (section 3) |

Errors follow `23_API_CONTRACT.md`. An unknown episode is 404 `EPISODE_NOT_FOUND`;
missing derived tables give HTTP 200 with `status: "unavailable"` and a reason.

## Coaching view (P9-29)

The root entry shows an animated pitch outline during module loading. The stadium
takes over as soon as the renderer opens, with no hold before descent. Reduced
motion bypasses the flight. General-purpose Google Material Symbols Rounded use
local paths in the HTML, with the [Apache licence](../../web/js/vendor/material-symbols-LICENSE.txt).

The tactical board shows shirts in team colours and uses dashed outlines for
extrapolated positions. The play starts with the recorded engagement and next action.
Cover & turn initially selects the first sample with both time estimates from engagement
to the recorded end of the carrier's possession. A missing end or no comparison uses
the anchor. An explicit link overrides that choice. Show just the one-second reach
comparison, the cover diamond, torso arrow and dashed head direction when supported.
The three closest other duels use their own anchor frames. A neighbour need not belong
to the same group. The browser reads the coaching account aloud on request.
Source events and model details remain expandable.

Defensive Twin gives a coaching question per view. A selected run names the runner,
the subtype and the player in possession where available. Clear that context outside
the episode or on a new subject. A visual access score cannot establish gaze,
attention or scan quality.
