# Pose2Pitch UX audit (before the insight-first redesign)

Audited on 2026-10-10 against branch `claude/keen-davinci-oxjxyb` (commit `2c42011`),
with the processed official data (tracking/events/phases for 1925299 and 1996435; pose =
official one-phase sample of 1925299 only; full pose archives unreachable from this
environment). Sources: `web/index.html`, `web/css/app.css`, `web/js/*.js`, the
screenshots in `artifacts/ui/`, the browser tests in `tests/` and the `scripts/verify_*.py`
live checks.

## 1. What an analyst sees today

```text
DEFENSIVE TWIN                               Analytics Cup 2.0 · Source badge
[Match][Tactics][Players][Biomechanics][Physical demand][Source readers]   <- 6 views
Home  0 - 1  Away   · match <select>
┌ Squad list ┐┌ 3D pitch (3D/2D/POV · 4 layers · camera · focus · full) ┐┌ Player card ┐
│ 18 rows    ││ frame info, body counts                                  ││ 3D Pose     │
│            ││                                                          ││ Orientation │
│            ││ distances strip                                          ││ Readiness   │
│            ││ slider · 5 transport buttons · seek box · time · speed   ││ Analysis    │
└────────────┘└──────────────────────────────────────────────────────────┘└─────────────┘
┌ Match context: 6 KPIs (mostly "—") + 8-row event table ┐┌ Temporal chart (30 s) ┐
```

The landing view opens on the first stored pose sample of match 1925299, with a centre
back pre-selected, the clock at a moment where nothing tactically relevant happens and
no statement of what the product is for.

## 2. Findings

| # | Finding | Evidence | Severity |
|---|---|---|---|
| F1 | **No entry point to an insight.** The app opens on a tool, not on a finding. The research question (what pose adds beyond XY) is never stated on screen. | `workspace-match-1440.png` | critical |
| F2 | **The main research comparison is buried.** XY vs pose-conditioned reach is the 4th tab of the right panel, drawn on a ~300 px canvas, only after pressing "Analyse moment". | `analysis-reach.png` | critical |
| F3 | **Navigation duplicates the same screen.** Five of six top tabs (Match, Tactics, Players, Biomechanics, Physical demand) show the same pitch, roster and charts in different panel subsets (`panels.js` `views`). Users cannot predict what a tab changes. | `panels.js` | high |
| F4 | **Competing control clusters.** Around the pitch: 3 view modes, 4 layers, a camera select, 3 icon buttons, 5 transport buttons, a seek form, a speed select and a reload button — 19 controls before any analysis. | `index.html` | high |
| F5 | **Empty KPIs dominate.** The "Match Context" band shows Phase, Pressure, EPV Δ, Time to impact, Passing options; at most frames 4–5 of them are "—". | `workspace-match-1440.png` | high |
| F6 | **Low-value tables.** The 8-row event table repeats "SkillCorner contextual row" as detail. The physical-demand table (36 rows) is unrelated to the defensive research question but occupies the largest area on its tab. | `workspace-metrics-1440.png` | medium |
| F7 | **Unclear metrics.** "Pose readiness proxy", DRS gauge (54/100), "Review index" are shown without a question, baseline or meaning. DRS dominates the player card even though it is a project heuristic. | `workspace-metrics-1440.png` | high |
| F8 | **3D is the default explanatory view.** A broadcast-angle 3D pitch compresses the far side; labels overlap; distances are hard to read. 3D is a good inspection tool but a weak explanatory one. | all workspace screenshots | medium |
| F9 | **Time context is missing.** Playback is the full 96-minute match. There is no notion of an episode, of "before/after", or of the observed outcome. | playback bar | high |
| F10 | **Branding is inconsistent.** "DEFENSIVE TWIN", "Defensive Twin API", "Pose2Pitch" (repo/README), "SkillCorner Open Data" (footer, styled like a product logo). | header, footer, README | medium |
| F11 | **Uncertainty is shown but not explained.** Labels such as "Bodies 19/22 \| 3 no pose \| 2 low / 0 unknown confidence" and "facing ambiguous" are accurate but not translated into what the analyst can still conclude. | match toolbar | medium |
| F12 | **Mobile is a long stack of desktop panels.** At 375 px the pitch is ~200 px high and the analysis lives below several unrelated panels. | `workspace-*-375.png` | medium |

## 3. What works and must be kept

- Period-aware playback clock (ADR-0004), windowed segment cache, single-flight loading
  and stale-response guards (`playback.js`, tested in `test_playback_browser.py`).
- Measured-only pose rendering with honest missing states (`pose-buffer.js`, `pose.js`,
  `pose3d.js`, `match3d.js`; tested in `test_pose_viewer.py`, `test_match3d.py`).
- Experimental labelling, model versions and limitations returned by every analytical
  endpoint (`analytics_api.py`).
- Pre-declared case-study rule with a full eligibility funnel (`reports.py`, spec 27).
- Provenance endpoint with experiment and derived-table lineage.
- Graceful image fallbacks for optional player/club assets.

## 4. Functionality that must remain reachable

| Capability | Today | Destination after redesign |
|---|---|---|
| Full-match 3D/2D/POV replay with team bodies | Match tab | Research Lab › Replay workspace |
| Roster search and player selection | left panel | Research Lab › Replay workspace; Match Studio episode filters |
| Selected-player 3D pose, front/side/top | right panel | Match Studio (pose inspector) and Research Lab |
| Body orientation, angle to ball | right panel | Match Studio (measured facing on pitch) and Research Lab |
| DRS core/context components | Readiness tab | Research Lab › Replay workspace (labelled EXPERIMENTAL) |
| Reach / Space / Vision / Options moment analysis | Analysis tab | Match Studio (episode layers) and Research Lab |
| Joint angles, stance, trunk lean | Biomechanics view | Research Lab › Replay workspace |
| Pose readiness timeline | Temporal panel | Research Lab › Replay workspace |
| Event/phase context and seek-to-event | Context panel | Match Studio (episode timeline, "what happened next") and Research Lab |
| Physical demand and review flags | Physical demand view | Research Lab › Physical demand |
| Native SkillCorner Tracking Viewer / Events Explorer | Source readers view | Research Lab › Source readers |
| Model versions, experiments, derived-table lineage | `/api/provenance` (no UI) | Research Lab › Models & provenance |
| Post-match report and case-study funnel | `/api/matches/{id}/report` (no UI) | Insights and Research Lab › Models & provenance |

## 5. Before → after user flow

**Before** (task: "show me a moment where body pose matters"):
1. Land on a 3D replay at an arbitrary time. 2. Guess a player. 3. Scrub a 96-minute
timeline. 4. Open the right panel's 4th tab. 5. Press "Analyse moment". 6. Read a
300 px top-down canvas and a bullet list of model versions. 7. Decide on your own
whether the result is reliable. There is no way to discover that the only usable pose
window is 12 s long, in the 2nd half, at 77:34.

**After** (insight-first): 1. Land on **Insights**: a headline research question, the
evidence that exists, and the episodes where it can be inspected. 2. Open the episode
in **Match Studio** at the right time, with the right players already focused. 3. Step
through Observe → Understand → Compare → Explain → Evidence on a large 2D pitch with
synchronized playback. 4. Open **Research Lab** for the raw tools, at the same match,
time and player.

## 6. After: curated evidence

Screenshots from `scripts/verify_ux.py` against the processed store (official pose sample),
in `artifacts/ui/ux_v2/`: `insights-{1440,768,375}.png`, `studio-{observe,understand,compare,explain,evidence}-1440.png`,
`studio-compare-{768,375}.png`, `studio-xy-only-compare-1440.png` (no pose),
`studio-pose-inspector-1440.png`, `lab-replay-from-studio-1440.png`, `lab-models-1440.png`.
The pre-redesign screenshots in `artifacts/ui/` are kept unchanged as the "before" state.
(Repository consolidation, 2026-10-10: the before-state screenshots cited above are
kept, namely `workspace-{match,metrics}-1440.png`, `workspace-*-375.png` and
`analysis-*.png`. The uncited initial-release screenshots were removed; they remain in
Git history at `549a634`.)

How the findings were addressed: F1/F2 — Insights opens on the research question and
the Compare step makes the XY-vs-pose comparison the centre of a large pitch; F3/F4 —
three destinations, Studio controls reduced to play, step, timeline, model mode,
framing and 3D pose; F5/F6 — empty KPIs and the generic event table replaced by
step narratives and event callouts; F7 — every number has a question, a baseline and a
status; F8 — 2D explanatory pitch, 3D kept for inspection; F9 — episodes with key
moments and "what happened next"; F10 — Pose2Pitch product, Defensive Twin engine;
F11 — quality stated in words (inspection only, no measured pose, gates); F12 —
pitch-first mobile layout.
