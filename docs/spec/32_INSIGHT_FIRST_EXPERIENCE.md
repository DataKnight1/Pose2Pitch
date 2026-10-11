# Insight-First Experience (ux_v2)

Status: implemented on branch `claude/fervent-pascal-uhbk1i` (2026-10-10). Supersedes the
layout parts of `04_DASHBOARD_VISUAL_SPEC.md`; that document's visual-truth and null
rules still apply. Audit and before/after flow: `docs/product/UX_AUDIT.md`.

**Principle: insight first, evidence second, tools third.** The analyst should be able
to answer, for one moment, without reading documentation:

1. What happened on the pitch? (observed)
2. What tactical opportunity or constraint existed? (observed + model)
3. What does the player's measured body configuration change in the model? (model)
4. What happened next? (observed)
5. How reliable is the conclusion? (quality, lineage, research status)

## 1. Information architecture

Three destinations, one shared context (match, episode, time, player). Hash routes keep
the app a static page served by FastAPI (no Node/npm, no build step).

| Route | Destination | Purpose |
|---|---|---|
| `#/insights` (default) | **Insights** | Curated findings with status, evidence and deep links to episodes |
| `#/studio/{match_id}/{episode_id}[/{step}]` | **Match Studio** | One tactical episode: large 2D pitch, synchronized playback, Observe → Understand → Compare → Explain → Evidence |
| `#/lab/{section}[?match=&clock=&player=]` | **Research Lab** | Advanced tools: `replay` (full-match 3D/2D/POV workspace, pose, DRS, biomechanics), `demand` (physical demand), `readers` (native SkillCorner readers), `models` (provenance, experiments, case-study funnel) |

Rules:

- No other top-level navigation. Lab sections are a single sub-navigation, not views of
  the same panels.
- Every Studio element that has a deeper tool links to it with the same match, playback
  clock and player (`Open in Research Lab`).
- Episode navigation (previous/next, episode list filters) never resets the match.
- The legacy workspace is lazy-loaded the first time `#/lab/replay` opens.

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

## 4. Design system (ds_v1)

Tokens live in `web/css/tokens.css`; components never use raw colours.

- **Surfaces:** `--bg #0a0f13`, `--surface-1 #10171c`, `--surface-2 #162027`,
  `--surface-3 #1d2932`, `--line #233039`. Text: `--text #e9eff3` (15.6:1 on bg),
  `--text-2 #a8b5be` (8.6:1), `--text-3 #7f8d97` (5.1:1).
- **Semantic colours (never team colours):**
  - `--observed #e9eff3` — what was measured;
  - `--xy #4cc9f0` — tracking-only baseline;
  - `--pose #c39bff` — pose-conditioned estimate;
  - `--feasible #37d39a` / `--infeasible #ff7a7a` — model option feasibility;
  - `--caution #f2c14e` — quality warnings, experimental status;
  - `--event #ffffff` — event annotations.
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
- **Type:** system UI stack, 4 sizes (12/14/17/24 px, display 32 px), tabular numerals
  for values. **Spacing:** 4-px scale (4, 8, 12, 16, 24, 32, 48). **Radius:** 6/10 px.
- **Progressive disclosure:** formulas, versions and parameters sit in `<details>`;
  quality and status are never hidden.
- **Responsive:** 1440 px (pitch + narrative side by side, pitch ≥ 820 px wide),
  768 px (stacked, pitch full width), 375 px (pitch full width, steps as a scrollable
  segmented control, no horizontal page scroll).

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
