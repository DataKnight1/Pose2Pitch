# Pose2Pitch

**[SkillCorner Analytics Cup 2.0] From Body Pose to Tactical Intelligence**

## The question

A defender who faces the wrong way needs time to turn, and a ball carrier often looks
where the ball is about to go. Tracking data records where players are and how fast
they move, but not which way their bodies face. SkillCorner's new 3D body-pose data
does. Pose2Pitch asks one narrow question about defending: **what does 3D body pose
add beyond XY tracking?** It answers with two concrete tests:

1. **Movement:** does body orientation help predict where a player gets to in the
   next 0.5–2 s?
2. **Pass target:** does the ball carrier's head direction help predict which
   teammate receives the pass?

## Data

The data is SkillCorner Open Data for the two pose-enabled A-League matches:
1925299 (Brisbane Roar v Perth Glory) and 1996435 (Sydney FC v Adelaide United). It
covers tracking at 10 Hz, 3D body pose at 25 Hz with a per-joint error estimate,
Dynamic Events and phases of play. Every file is downloaded at a pinned revision and
verified by hash. No video, external tracking or scouting data is used.

## Method

The research engine, **Defensive Twin**, keeps the data honest before modelling:

- **Time:** pose joins tracking by period and timestamp; the match clock repeats
  after 45:00 in both halves.
- **Missing pose:** stays missing, and is never interpolated across gaps.
- **Uncertainty:** joints whose error estimate exceeds 15 cm are left out of facing.
- **Facing:** torso facing comes from left/right shoulder and hip geometry, checked
  against the head. It stays unresolved when the signals disagree, because a body
  axis alone cannot tell front from back.

Each question first gets a **tracking-only baseline**:

- **Movement:** a damped constant-velocity model with a reachable region.
- **Pass target:** a conditional-logit model over every teammate, using geometry
  known at decision time: distance, progression, pass-line interception margin and
  receiver advantage.

The pose features are then added on **identical samples**. Hypotheses, metrics and
success criteria were committed before any full-pose result existed. Every model is
trained on one match and tested on the other. 95 % confidence intervals come from a
block bootstrap over player and period.

## Results

| Test (held-out 1925299 / 1996435) | Pre-registered verdict | Effect of adding pose |
|---|---|---|
| Pose coverage | descriptive | 98.3 % of camera-detected player-frames have pose; facing resolved in 97.5 % |
| Direction change > 45° within 1 s (torso facing) | **not met** | log-loss −0.0004 [−0.0009, +0.0001] / −0.0007 [−0.0012, −0.0002] |
| Displacement error at 1–2 s | **met, small** | about 1.0 % / 1.3 % lower |
| Reachable region at 95 % coverage | **not met** | larger at 1 s on one match; 5–6 % smaller at 1.5–2 s is post-hoc only |
| Pass target, head 0.3 s before release | **met** | top-1 accuracy 0.33 → 0.55 / 0.32 → 0.49; +0.43 / +0.44 log-likelihood per pass |
| Same, earlier decision times (exploratory) | not pre-registered | about a third of the gain remains at 1.0 s, a tenth at 1.5 s |

**What this means.**

- **Movement:** body orientation adds little to short-term movement prediction once
  velocity and acceleration are known. The gain is real but small, and the primary
  test, predicting sharp turns, fails on one match.
- **Pass target:** head direction is a strong predictor of the target, but mostly in
  the last half-second, when the head is turned as the pass is played. That makes it
  a late cue, not evidence of scanning or awareness.
- **Scope:** both findings are predictive, from two matches, and apply to
  camera-visible players. Nothing here measures what a player perceived.

## The product

![Match Studio, Compare step: one pressing action with reach from tracking only (blue) and with measured body orientation (purple)](artifacts/ui/ux_v2/studio-compare-1440.png)

*Match Studio, Compare step. The pose-conditioned model charges the defender a 174°
turn: 2.01 s to the goal-side cover point instead of 1.75 s. This episode fails the
pre-declared pose-quality gate, so the app labels it "inspection only": it shows the
model's behaviour, not evidence.*

**Pose2Pitch** puts the research in front of an analyst, insight first:

- **Insights** states the question, the recorded verdicts and the representative case
  studies. A seeded, pre-declared rule chooses them, never the outcome.
- **Match Studio** walks through one defensive episode in five steps: observe,
  understand, compare, explain, evidence. Values are labelled as observed, derived,
  from pose or model, with their source and version.
- **Research Lab** holds the full-match 3D/2D replay with team bodies, physical
  demand, SkillCorner's native viewers, and every experiment record.

Everything is open source: Python, DuckDB, FastAPI and vanilla JavaScript, with no
build step. The verified loader, period-aware synchronisation, facing resolver and
experiment store are reusable for any SkillCorner pose data.

## Reproduce

Requires Python 3.11+. Windows users can double-click `RUN_DEFENSIVE_TWIN.bat`.

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Full evidence chain, stopping at the first failure: download and hash-verify the
# sources (about 1.3 GB of pose archives), build and validate the store, audit pose
# retention, run the three pre-registered experiments and write the post-match reports.
python scripts/run_pose_evidence.py
git diff experiments/                              # metrics should match the committed records

python -m app.server --open                        # http://127.0.0.1:8000
```

Without the full pose archives, `python scripts/download_data.py --no-pose --pose-sample`
and `python scripts/process_data.py --pose-source sample` build a store that is
labelled partial. Tests and quality gates:

```bash
pip install -r requirements-dev.txt && pytest -q
```

## Limitations

- **Sample size:** only two matches from one league; leave-one-match-out is internal
  validation.
- **Visibility:** pose exists only for players the camera detects, 58–66 % of tracked
  player-frames, and pose and tracking are produced separately.
- **Facing:** facing agreement measures one estimator's internal consistency.
- **Models:** the turn-cost parameters are calibration knobs, not biomechanics.
- **Metrics:** every pose metric stays EXPERIMENTAL, and nothing is causal, medical
  or a measure of perception.

## Credits and links

Data: [SkillCorner Open Data](https://github.com/SkillCorner/opendata) and the
SkillCorner body-pose dataset (`SkillCorner/opendata-bodypose` on Hugging Face).
Licence: [MIT](LICENSE.md) for the original code; data and third-party files keep their own
terms ([NOTICE](NOTICE.md)).

- [Project guide](docs/development/PROJECT_GUIDE.md): data guarantees, modules, all
  results, quality gates.
- [Documentation index](docs/README.md) and [experiment registry](experiments/registry.md),
  each experiment with its pre-registration and run record.
- [Agent and contributor rules](AGENTS.md).
