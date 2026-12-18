# User guide

A tour of every view in the Pose2Pitch app. The screenshots show the real app; the labels and routes below are the ones in the interface.

Two things hold everywhere:

- **Every value says where it comes from.** *Observed* values are copied from a SkillCorner file; *derived* values are computed deterministically; *experimental* values come from an unvalidated research metric or heuristic. A missing value is shown as missing and is never interpolated across a gap.
- **The pitch is a reconstruction from tracking and pose data, not video.**

## Contents

- [Moving around](#moving-around)
- [Match cover](#match-cover)
- [Match pitch in 3D](#match-pitch-in-3d)
- [Pitch layers](#pitch-layers)
- [Live data drawer](#live-data-drawer)
- [Duels](#duels)
- [Replay and pose](#replay-and-pose)
- [Defensive Twin](#defensive-twin)
- [Physical demands](#physical-demands)
- [Models and evidence](#models-and-evidence)
- [Source data](#source-data)
- [Findings](#findings)
- [Tactical board](#tactical-board)
- [Accessibility](#accessibility)
- [Links and routes](#links-and-routes)

## Moving around

The header holds the primary navigation: **Pitch**, **Replay & pose**, **Defensive Twin**, **Physical demands**, **Models & evidence** and **Source data**. On a narrow screen it collapses into a **Menu** dialog. A **Skip to content** link is the first focusable element. The **Motion on / Motion off** button at the right of the header turns animation off or on (see [Accessibility](#accessibility)).

From the pitch, the tool links open over the paused match and **Back to pitch** returns to exactly the camera, layers and time you left. Opened by a direct link, the same tools are full pages with a research tab bar (Findings, Defensive Twin, Replay and pose, Physical demand, Models and evidence, Source data).

## Match cover

Route `#/insights` (the default). The app opens on a stadium seen from outside under the headline **Step inside the match.** A short text says the two matches are rebuilt in 3D from tracking and body pose.

![The cover: a stadium seen from outside with the headline Step inside the match and a list of matches to choose from](images/match-cover.png)

- **Enter the match** flies the camera down to the pitch. Scrolling does the same, and the page position is the only state: scroll back up to return to the cover.
- **Read the findings** opens the [Findings](#findings) page.
- **Choose a match** lists the matches with both club badges (neutral badges unless you supplied local images).

With reduced motion on, the flight completes straight away instead of animating.

## Match pitch in 3D

Route `#/arena`. The match is replayed in 3D from the 10 Hz tracking and the 25 Hz measured pose, on one match clock.

![The 3D match page: players on the pitch, the toolbar with camera buttons, the layers panel on the left, the live data drawer on the right and the transport bar below](images/match-pitch-3d.png)

**Toolbar.** *Match* and *Player* menus choose the match and the player to follow. The camera buttons are:

| Camera | View |
|---|---|
| Chase | Follows the selected player from behind |
| Player view | At player height, facing the ball |
| Orbit | Free camera: drag to orbit, Ctrl and scroll to zoom |
| 2D | Overhead tracking map; click a player to select them |

**Enter VR** appears only in a browser with a WebXR immersive session. The full-screen button (or F) fills the screen.

**Transport.** Play or pause, previous and next tracking sample (0.1 s), the match clock, a timeline with duel marks, a replay speed of 0.25x, 0.5x, 1x or 2x, and a **Jump to period** menu. **Previous duel** and **Next duel** jump to on-ball engagements and take the defender's place (see [Duels](#duels)).

**Readouts.** Under the toolbar the app shows the camera, the ball state and the tracking coverage at the current sample. A strip shows the selected player's speed, who has possession and the detection state. Where tracking is missing the app says so (for example "No tracking recorded at this moment") instead of drawing a guess.

**Tool links** along the bottom open [Defensive Twin](#defensive-twin), [Replay and pose](#replay-and-pose) (the selected player's pose panel), [Physical demands](#physical-demands) and [Models and evidence](#models-and-evidence).

## Pitch layers

The **Layers** panel switches model layers on the pitch. Each layer shows its evidence level, and **How sure are these models?** opens a card for every model with what it shows, how far it has been checked and its limits.

![The layers panel with threat squares drawn on the pitch, pass arcs in flight and a coloured one-second reach ring under the selected player](images/match-layers.png)

| Layer | Control | What it shows |
|---|---|---|
| Threat squares (xT) | Pitch surface | Squares replace the grass, coloured by the mean SkillCorner threat offered there and scaled by who can reach the square now. Experimental display. |
| Space control | Pitch surface | Squares take the colour of the team that would reach them first. Experimental; the percentages are not calibrated probabilities. |
| Squares / 3D, moving | Surface shape | Draws the surface flat or as columns in relief that move with play. |
| Pass threat (xT) | Play | Each pass flies as an arc from the passer, coloured by SkillCorner's threat value of the pass. A lost pass is grey. |
| Body load | Players | A leg or arm turns yellow or red during hard braking, a sharp cut, a sprint or a hand to the ground. |
| One-second reach | Players | A ring under the selected player: where they can be one second from now. |
| Names | Players | Player names above the bodies. |

A layer that cannot load is switched off, its panel says so, and the replay continues. The method of each layer is in [methods and metrics](methods-and-metrics.md).

## Live data drawer

The **Live data** drawer has four tabs. Every number counts only what has happened before the playhead, so nothing from the future leaks into the display.

| Tab | Contents |
|---|---|
| **Match** | Score, possession so far, a statistics table (shots, threat of passes tried, passes completed, pass accuracy, defensive duels, distance, high body load), threat per minute for the last 20 minutes, who is on the ball, the fastest player and the latest events |
| **Player** | The selected player's 3D body, which can be rotated with the mouse or the arrow keys, with speed, trunk lean, body axis and stance width. Four analysis modes: *Body*, *Orientation* (facing and readiness), *Twin* (compare cover times) and *Passes* (simulate ground passes). The three model modes pause the match on the current sample. |
| **Body load** | The selected player's flagged actions, the actions in progress now, a ranking of the most loaded players so far, and **Next high-load action**. **Replay** plays an action from behind the player at half speed, from 1.5 s before to 1.2 s after, with the loaded limb coloured. |
| **Duels** | See [Duels](#duels) |

The body-load flag marks a *potential-risk action* worth reviewing. It does not predict an injury and gives no probability.

## Duels

The **Duels** tab lists every defensive duel (on-ball engagement) of the match.

![The Duels tab with an open duel: the camera sits behind the defender, and the panel explains the cover, the body position and how the duel ended](images/match-duels.png)

- **Filters:** *With body pose*, *Led to a shot* and *All duels*.
- **Open a duel** to play it in a cinematic view. The camera moves behind the defender and the replay runs from three seconds before the duel to its end, then pauses.
- The panel explains the duel in plain words (who pressed whom, the turn and cover, how it ended). A live readout gives the distance to the ball carrier, whether the defender is goal-side, the angle of the body from the cover line, and the modelled time to get goal-side with the extra time attributed to the turn. Moment buttons jump to *Pass played*, *Duel starts*, *Pass received* and *Largest modelled delay*.
- **Similar duels** lists the five closest duels of the match and the group they belong to (for example how many duels look alike and what share won the ball back). The groups say which duels looked alike, not that they were tactically the same.
- **Tactical board** opens the duel in the [tactical board](#tactical-board).

## Replay and pose

Two places show measured pose.

**On the pitch.** The **Replay & pose** link opens the *Player* tab of the live drawer: the selected player's measured skeleton, with a coloured limb when a body-load action is active.

**Full-match workspace.** Route `#/lab/replay` is a larger workspace for one player at a time.

![The replay and pose workspace: a 3D match view, the squad list, the selected player's skeleton, orientation and readiness cards, joint angles and the event stream](images/replay-pose.png)

- *Squad* lists the players with a search box and a team filter. The match view switches between **3D**, **2D** and **Player POV**, with the layers *Tracking*, *Speed*, *Possession* and *Detection*, a camera preset (Broadcast, Overhead, Follow player), fullscreen and a playback bar (back five seconds, previous and next frame, play, forward five seconds, go to a time such as `45:10` or `2H 10:00`, speeds from 0.25x to 4x).
- The selected player has four tabs: **3D Pose** (with 3D, Front, Side and Top cameras), **Orientation** (body axis and the angle to the ball, with pose confidence), **Readiness** and **Analysis**.
- **Readiness** shows the Defensive Readiness Score out of 100 with its components. It is a project-defined, experimental heuristic, not a coaching grade. Confidence is shown beside it and is never weighted into it.
- **Analysis** pauses on a moment and draws one top-down layer (*Reach*, *Space*, *Vision* or *Options*). These estimate geometry from tracking and measured pose; they are not observed gaze or intent.
- *Pose and Biomechanics* shows knee and hip angles, stance width and trunk lean. *Temporal analysis* plots the pose readiness proxy for the last 30 seconds. *Match context* shows the current event, phase of play, pressure, the time to impact and the passing options, with an event stream.

Pose is shown only where it was measured. Nothing is drawn where no observation exists.

## Defensive Twin

Route `#/twin`. The research engine's workspace reads the body, the space and the threat on one match clock.

![The Defensive Twin workspace: a pitch coloured by arrival time, an inspector with numeric values and the controls for match, half, defender, horizon and view](images/defensive-twin.png)

**Selection.** *Match*, *Half*, *Defender*, *Focus* (the target; automatic by default) and *Horizon* (0.3, 0.5, 1.0, 1.5 or 2.0 s). **Find an action** lists recorded on-ball engagements, off-ball runs and defensive phases so you can open any moment.

**Views.**

| View | What it shows |
|---|---|
| Anatomy | The measured 3D skeleton (Orbit, Front and Side cameras) with a joint highlight and readiness |
| Space | Layers of arrival time (position-only, velocity-conditioned, tracking, pose-augmented, and their difference) and of spatial influence for one defender or the team |
| Visual access | Estimated visual access, occlusion, what lies outside the estimated field of view, and access-adjusted influence |
| Defensive unit | The defender's half or one of its channels (central, near touchline, far touchline) as a team view |
| Trace to source | The source tracking rows and events behind the selected moment (see [Source data](#source-data)) |

**Reading the pitch.** One layer is shown at a time with its scale, unit and provenance. Focus the pitch and use the arrow keys to move between cells; the numeric value of the selected cell appears below it. A time scrubber steps through tracking samples (0.1 s).

All Twin outputs are experimental model estimates. Visual access is a geometric estimate from head direction and occlusion; it does not establish gaze or perception.

## Physical demands

Open **Physical demands** from the header or the pitch. From the pitch it opens over the paused match; as a direct link (`#/lab/demand`) it is a Lab section.

![The physical demands dialog: a team comparison of distance, high-speed running and sprints above a sortable player table and a selected player's most common posture](images/physical-demands.png)

- **Team comparison:** total distance, high-speed running, sprint distance, accelerations, decelerations and sprint starts, as bars on a shared scale. Filtering the players never changes a team's totals.
- **Player table:** search, filter by team and sort by any measure. A dash means unavailable and is always sorted last.
- **Player profile:** minutes tracked, total distance and peak speed, plus the **most common posture** while high-speed running and while sprinting, with a measured example skeleton (trunk lean and knee bend in 10-degree bands) and its pose coverage and confidence. **Follow on pitch** returns to the player, and each example can be viewed on the pitch.

The review is descriptive: it is derived from valid tracking steps and is not a medical or injury assessment.

## Models and evidence

Route `#/lab/models`. This page answers *how sure are we?*

![The models and evidence page: model cards with evidence levels, an experiments table and metric versions](images/models-evidence.png)

- **Results**, **Pitch models** and **Experiment records** are three sub-pages.
- **Model cards** list each model of the match page with its version, evidence level (*empirically supported*, *partly supported*, *descriptive*, *provider value* or *not validated*), the check behind it and its limits.
- **Defensive Twin movement study** shows the recorded comparison of tracking-only and pose-enriched models for each held-out match.
- **Experiments** lists each recorded run with its status and commit. **Case-study eligibility** shows every engagement and the first gate it fails. **Metric and model versions**, the **derived-table lineage catalogue** and **Limitations and what is not claimed** close the page.

Numbers that come from experiment records appear once the research pipeline has produced them (see [research](research.md)). Without a record, a card reads "Not checked yet" instead of showing a number. The public demo ships a snapshot of the aggregate experiment results, so its Results and Experiment records tabs are filled. A fresh research run replaces the snapshot.

## Source data

Routes `#/lab/tracking` and `#/lab/events`. The app serves the processed match data itself, on the same match clock as the rest of the app.

![Source data: the tracking table with the pitch at one 10 Hz sample, and the event log beside the source fields of the selected event](images/source-data.png)

- **Tracking:** pick a match, period and player, then step through 10 Hz samples with a slider or the arrow buttons, or enter a match time as `mm:ss.s`. The pitch shows all players and the ball at that sample, and a detail panel lists each object's X, Y and detection state (observed or extrapolated).
- **Events:** the SkillCorner Dynamic Events log, filterable by period, player and event type, with an option to show only events within 15 seconds of the selected time. Select an event to see its source fields or open the matching tracking frame.

## Findings

Route `#/findings`. Five findings tell the story of the research, each with a link into the app and a link to its evidence.

![The findings page: five numbered findings with a headline, two short paragraphs, links into the match and a schematic drawing](images/findings.png)

The findings cover the one-second reach ring, space control and pass completion, threat squares and shots, the lack of a posture gain in the one-second forecast, and body-load actions. Below them, *The research in detail* holds the Defensive Twin engagement study, a note on how tracking and 3D pose differ, a featured defensive episode to replay with more curated episodes, and the tracking-only baselines with their held-out results, uncertainty and data coverage (how many engagements pass each eligibility gate). It ends with a link to Models and evidence. The drawings are schematic; the numbers come from the experiment records ([research](research.md)).

## Tactical board

Route `#/studio/<match>/<episode>`. The board is a two-dimensional view of one defensive duel with synchronised playback. It is reached from the **Tactical board** button of an open duel or by a shared link.

![The tactical board: an overhead pitch with the defender, the carrier and the cover point, a three-step explanation panel and a transport bar](images/tactical-board.png)

- **View:** *2D tactics* or *3D*; *Tracking only*, *With body pose* or *Both* movement models; **Full pitch** toggles the framing. A key-moments strip jumps within the duel.
- **Three steps:** *The play*, *Cover & turn* and *Evidence*, each explained in the right-hand panel with its lineage and versions. **Narrate** reads the explanation aloud using local speech synthesis.
- **Browse duels** opens a searchable list with the filters *With measured pose*, *Possession led to a shot* and *All engagements*. **Share moment** copies a link to the step and time. **Inspect measured pose** opens the measured 3D skeleton of the focal defender (3D, Front, Side or Top).
- **Similar duels in this match** lists the duels that look alike.

Keyboard: Space plays or pauses; the left and right arrows step 0.1 s (with Shift, 1 s); 1 to 3 jump to a step; J and K move to the previous or next duel; Home and End go to the start or end of the window.

## Accessibility

- **Reduced motion.** The header button **Motion on / Motion off** (`aria-pressed`) saves your choice in the browser. Without a saved choice the app follows the system setting `prefers-reduced-motion`. With motion off, the cover flight completes immediately, the pitch layers change without animated reveals, and playback does not start by itself.
- **No WebGL.** If 3D cannot start, the match page says "3D is unavailable in this browser. Showing the tracking map." and uses the overhead 2D map. The pose viewers draw a 2D projection of the measured joints and say that WebGL rendering is unavailable. If a WebGL context is lost it is restored when the browser allows it.
- **Keyboard.** All controls are native buttons, links, menus and form controls, and dialogs trap focus. On the match page, Left and Right step one sample (Shift: ten), Space plays or pauses, and F toggles full screen. In the Orbit camera the arrow keys turn the camera instead of stepping, and Home resets it. Tab lists support arrow keys, Home and End. The pitch and pose canvases in the Twin, and the rotating body in the Player tab, respond to the arrow keys and announce their state.
- **Screen readers.** Landmarks and labels are set on every region, tables use header cells, values changing during play use polite live regions, and the cell inspector of the Twin pitch gives the numeric value of the selected cell.
- **Colour.** Evidence levels and layer legends are also written in words, not only in colour.

## Links and routes

The address bar holds the state, so a link reproduces a view.

| Route | View |
|---|---|
| `#/insights` | Cover |
| `#/arena?match=ID&t=MS&player=ID&camera=NAME&layer=NAME&relief=1` | Match pitch at a moment. `camera` is `chase`, `player`, `broadcast` or `map`; `layer` is `threat` or `space` |
| `#/twin?match=ID&period=N&t=MS&player=ID&target=ID&horizon=MS&mode=NAME` | Defensive Twin at a moment. `mode` is `anatomy`, `space`, `vision`, `team` or `data` |
| `#/lab/replay`, `#/lab/demand`, `#/lab/models`, `#/lab/tracking`, `#/lab/events` | Lab sections |
| `#/findings` | Findings |
| `#/studio/MATCH/EPISODE/STEP` | Tactical board; `STEP` is `observe`, `compare` or `evidence` |

The static viewer and the public demo use the same views with a simulated match between invented teams. Its movements, detection gaps and pose uncertainty are calibrated on aggregate statistics of the real data. Its library page also offers **Open match package** for local `.p2p` files, which stay on your device, and links to the [film](../web/film/index.html). Locally, the film is served at `/film/`.
