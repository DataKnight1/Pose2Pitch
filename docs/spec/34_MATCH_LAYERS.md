# Match layers

The models drawn on the match page and the numbers in its live drawer. Decision:
[ADR-0011](adr/0011-one-match-page-with-layers.md). Routes:
[API contract](23_API_CONTRACT.md). Code: `app/threat.py`, `app/body_load.py`,
`app/live_match.py`, `app/pass_threat.py`, `app/model_register.py`, `app/live_api.py`,
`web/js/model-marks.js`.

All of them use only the two configured SkillCorner matches.

| Version | Shows | Lineage |
|---|---|---|
| `threat_surface_v1` | mean SkillCorner threat offered in each square | DERIVED from SOURCE `xthreat` |
| `pass_threat_v2` | each pass as an arc, coloured by SkillCorner's threat of the pass | SOURCE |
| `reach_xy_v1` (display) | where the selected player can be one second from now | DERIVED, calibrated |
| `pitch_control_v1` | which team reaches each square first | EXPERIMENTAL |
| `body_load_v1` | potential-risk actions and the limb that carries them | EXPERIMENTAL |
| `live_match_v1` | running score, shots, passes, threat, duels, distance, possession | SOURCE counts, DERIVED possession and distance |

## Grid

21 columns × 14 rows, 5 m × 4.86 m on a 105 × 68 m pitch. Cells are listed row by
row from the lowest y, and in each row from the lowest x. The grid is symmetric, so
reversing the list turns the attack around.

## Threat surface (`threat_surface_v1`)

SkillCorner attaches an expected-threat value (`xthreat`) to every passing option. The
surface places each option where its player stood at `peak_passing_option_frame`,
turns the attack left to right, and takes a Gaussian-weighted mean per square.

- Kernel: 4 m standard deviation. Both matches are pooled (5,359 options).
- The surface is mirrored across the long axis. Each option counts once in the sample size.
- A square with a summed kernel weight below 4 is null and stays empty on the pitch.
- The highest square is 0.111.

It describes the options that occurred in two matches. Options that nobody offered
are not represented, so it is not a complete xT model. No published value grid is
used, because the competition allows no outside football data.

**On the pitch.** The experimental display `live_threat_v1` uses the square root
of (oriented threat × possession-side control fraction / surface maximum) for both
colour and relative height. Reverse only the historical surface when attacking left.
The control grid is already in tracking coordinates. Leave cells empty if the historical
estimate is missing or neither side reaches the cell within six seconds. Suppress stale
grids on possession changes and missing ball samples. The flat map uses the same colours.
This is a display of reachable passing threat, not a new estimate of goal probability.
The validation of the historical surface does not validate this product.

## Pitch control (`pitch_control_v1`)

Arrival time of every tracked player at every square (`reach_xy_v1`), with the team in
possession limited by the flight time of the ball. The two best times go through the
`interception_v1` logistic. Values are whole percentages for the team in possession.

- Step: 400 ms by default. A request covers at most 20 s.
- A sample without a team in possession, a tracked ball or a known attack direction
  has a null grid, and the pitch shows empty squares.
- A square that nobody reaches within 6 s retains 50% in the model and has reachable=false on the display.
- The browser blends two samples of one possession for display. It never blends across
  a change of possession or a gap longer than 800 ms.

The percentages come from fixed parameters. They are not calibrated probabilities.

## Body load (`body_load_v1`)

Marks actions that put a high demand on one part of the body.

| Action | Elevated | High | Limb |
|---|---|---|---|
| Hard braking | at least 3 m/s² from at least 4 m/s | at least 4.5 m/s², or knee flexion below 30° | planted leg |
| Sharp cut | at least 3 m/s² across the running direction, from at least 4 m/s | at least 4.5 m/s², or knee flexion below 30° | planted leg |
| Sprint | at least 7 m/s for 500 ms | at least 8 m/s | both thighs |
| Hand to ground | hand below 0.3 m with the hips below 0.6 m, for 160 ms | not used | that arm |

- Acceleration is the change of the causal 10 Hz velocity over 400 ms, split along and
  across the running direction, and has to last 200 ms. A change over 9 m/s² or a speed over 11 m/s is treated as
  a tracking error and ignored. Extrapolated positions are excluded and gaps are never bridged.
- The planted leg is the foot furthest against the acceleration. It needs both feet at
  least 15 cm apart, with joint errors inside the limits of `BodyLoadPolicy`, within 60 ms
  of the action. Otherwise the side is unknown: both legs are marked and the text says so.
- The colour stays 900 ms after the action so that it can be seen. This is display only.

**What it means.** A coloured limb marks a *potential-risk action*: a moment worth
reviewing. It does not predict an injury and gives no probability. The data has no
injury records, so nothing can be trained or tested against injuries, and the flag has
no known accuracy for that purpose.

**Thresholds.** They are project settings, not medical limits. Video studies of real
injuries motivate the kinds of action: pressing and tackling with braking or cutting
for knee ligament injuries ([Della Villa and others, 2020](https://bjsm.bmj.com/content/early/2020/06/19/bjsports-2019-101247)),
and sprinting and stretching for hamstring injuries
([video analysis of 52 cases in German professional football](https://bjsm.bmj.com/content/56/3/165)).
Only their abstracts were read. They do not supply the numbers in the table, and the
30° knee limit has no checked source.

Counts in the two matches: 1,206 actions in 1925299 and 1,534 in 1996435.

## Live ledger (`live_match_v1`)

A list of dated events and two running totals. The browser adds up what lies before the
playhead, so a number on screen has always happened at that moment of the replay.

| Number | Source |
|---|---|
| Passes, shots, goals | `player_possession` rows, dated when the possession ends |
| Threat of passes tried | `xthreat` of the targeted passing option |
| Defensive duels | `on_ball_engagement` rows |
| Possession | 10 Hz samples with a team in possession, in 5 s steps |
| Distance | 10 Hz distance per team, in 5 s steps, without speeds over 11 m/s |
| High body load | `body_load_v1` actions at the high level |

Only goals that SkillCorner attaches to the shot are counted. The totals equal the final
scores of both matches (0–1 and 4–1). Pass accuracy stays empty until a first pass.

## Pass threat (`pass_threat_v2`)

`pass_threat_v1` drew passes of right-to-left attacks in the mirrored half: Dynamic Events gives
positions as if the team attacked left to right. v2 turns them back with the row's
`attacking_side`; arc starts now lie a median of 0.0 and 0.16 m from the passer's tracked
position.

Every `player_possession` that ends in a pass: release time (`end_timestamp_ms`), passer,
targeted player, outcome, the `xthreat` of the targeted option, the start (`x_end`,
`y_end`) and the end (the reception when the pass is completed and SkillCorner has it,
otherwise the target at the pass moment). Nothing is computed beyond the playback clock.

**On the pitch.** An arc grows from the passer at a typical pass speed (16 m/s, shown for
0.35 to 1.6 s), rises with its length, and lands on a ring. Its colour goes from pale to
yellow to red with the square root of the threat, capped at 0.2. A completed pass is
labelled `+0.032 xT`; a lost pass is grey and labelled `Pass lost`. The arc stays 1.1 s
after landing and fades over the last 0.45 s.

## One-second reach on the pitch

`reach_xy_v1` with the calibrated display parameters of `config/settings.json`: a disk
under the selected player for a one-second horizon. The browser computes the velocity as
the causal least-squares slope over the last 400 ms and draws nothing unless all five
10 Hz samples are present, as `kinematics_v1` requires.

## Evidence on the page (`model_register_v1`)

`/api/models` lists every model of the page with what it shows, its evidence level
(AGENTS.md §9.4), the check behind it and its limits. The three layer-validation cards
use the optional layer validation v02 record. Missing validation results appear as
*Not checked yet*. Threat and control appear as descriptive without that evidence. The
reach card takes its held-out coverage from `config/settings.json`, which cites the
reachability baseline. The body-load and live-data texts are fixed. Each switch shows the level; the
button *How sure are these models?* opens every card.

| Model | Level | Check |
|---|---|---|
| `pass_threat_v2` | provider value | AUC 0.93 and 0.90 for passes that led to a shot |
| `threat_surface_v1` | empirically supported | ρ 0.995 between matches; held-out AUC 0.94 and 0.91 for passes that led to a shot |
| `pitch_control_v1` | empirically supported | AUC 0.82 and 0.74 for pass completion; not calibrated |
| `reach_xy_v1` | empirically supported | 95.7% and 94.1% held-out coverage at 1 s |
| `body_load_v1` | not validated | no injury records; consistency check only |
| `live_match_v1` | descriptive | totals equal both final scores |

## Similar duels (`duel_clusters_v1`)

Shown on the Duels page. Every `on_ball_engagement` of a match is described at its start
by the causal 10 Hz kinematics of the defender and the ball carrier: the carrier's
position turned so the carrier always attacks towards +x, the distance from the long axis,
the defender-carrier distance, the defender's speed, the closing speed and the carrier's
speed. k-means (k-means++ start, seed 20261214, six groups) runs on the standardised
features; each group gets a plain-words label from its centre, and each duel its six
closest duels. The outcome is never a feature; the regain and shot shares of each group
are reported beside it. Duels without kinematics for both players are left out (4 and 5
of 930 and 1,025). The groups say which duels looked alike, not that they are tactically
the same.

## Missing data

Each layer is optional. If one cannot load, its controls are switched off, its panel says
so, and the replay continues. If the control model stops answering, the page says so and
asks again after 3 s.

## Tests

`tests/test_threat.py`, `tests/test_body_load.py`, `tests/test_live_match.py`,
`tests/test_pass_threat.py`, `tests/test_model_register.py` (rules and routes),
`tests/test_match_page_browser.py` (page, pass arcs and reach), `scripts/verify_arena.py`
(both real matches), `tests/test_layer_validation.py` (validation helpers).
