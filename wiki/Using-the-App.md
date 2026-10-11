# Using the app

The app follows *insight first, evidence second, tools third*. It has three
destinations that share one context (match, episode, time, player). The full
specification is [spec 32](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/32_INSIGHT_FIRST_EXPERIENCE.md).

## Insights (`#/insights`)

The research question, the recorded verdicts of the pre-registered experiments, and
curated moments. Each card shows what was observed, what the model estimates, the
baseline, the uncertainty and a deep link. With the full pose archives the pose
moments are the representative case studies chosen by a seeded, pre-declared rule
(`insight_rule_v2`), never by outcome.

## Match Studio (`#/studio/<match>/<episode>`)

One defensive episode on a large 2D pitch with synchronized playback, in five steps:

1. **Observe:** what happened.
2. **Understand:** who pressed whom, and the ball carrier's options.
3. **Compare:** reach from tracking only versus reach with measured body orientation.
4. **Explain:** the turn the model charges, the cover point, the timing.
5. **Evidence:** every value with its lineage, versions and the held-out results.

Keyboard: Space plays or pauses; ← and → step 100 ms (with Shift, 1 s); 1–5 jump to
a step; J and K move to the previous or next episode.

## Research Lab (`#/lab/<section>`)

| Section | Contents |
|---|---|
| `replay` | Full-match 3D, 2D and player point-of-view workspace with team bodies, measured pose, DRS and biomechanics |
| `demand` | Physical demand per player (descriptive, not medical) |
| `readers` | SkillCorner's own Tracking Viewer and Dynamic Events Explorer on the local files |
| `models` | Provenance, experiment records and the case-study funnel |

The Lab opens at the same match, time and player as the Studio episode you came from.

## Reading the labels

Every value says where it comes from:

| Label | Meaning |
|---|---|
| Observed | Copied from a SkillCorner file |
| Derived | Computed deterministically from the data |
| From pose | Derived from measured 3D body pose |
| Model | Output of a model with stated assumptions |
| Experimental | An unvalidated research metric or heuristic (for example DRS) |

Missing pose is shown as missing, and bodies blended between two measured samples are
marked as such; nothing is interpolated across gaps. The pitch is a reconstruction
from tracking data, not video.
