# Pose2Pitch

**What does 3D body pose add to football tracking data?** Pose2Pitch tests this on two SkillCorner A-League matches. It compares XY tracking with tracking plus measured body pose, and turns both into a 3D match viewer, a defender-level workspace (the research engine, Defensive Twin) and reproducible experiments.

**Main finding.** Head direction improved pass-target prediction just before release. Torso orientation added little to short-term movement prediction. Both results are predictive, from two matches, and neither measures what a player saw.

![Pose2Pitch 3D match page with threat squares, pass arcs and a one-second reach ring](docs/images/match-pitch-3d.png)

## Live demo

[Open the demo](https://dataknight1.github.io/Pose2Pitch/). It is a simulated 6.5-minute match between invented teams. Its movements are calibrated on aggregate statistics of the real data, and it is built by the same code. It contains no competition data and runs in your browser. The [36-second film](https://dataknight1.github.io/Pose2Pitch/film/) shows the main views.

## Quick start

Requires Python 3.11 or newer. Run from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python scripts/pipeline/download_data.py --no-pose --pose-sample
python scripts/pipeline/process_data.py --pose-source sample
python -m pose2pitch --open
```

The browser opens at `http://127.0.0.1:8000`. The official pose sample builds a partial store for exploring the interface; it does not reproduce the findings. On Windows, `RUN_DEFENSIVE_TWIN.bat` runs the full-data setup and starts the app.

## What you can do

- **Match page:** both matches in 3D, with threat squares, space control, pass arcs, a one-second reach ring and body-load flags, plus live statistics and duels.
- **Replay and pose:** measured 3D skeletons, orientation and biomechanics per player.
- **Defensive Twin:** body, space and visual access on one match clock.
- **Physical demands, models and evidence, source data, findings, tactical board.**

Every value carries a lineage label (source, normalised, derived or experimental), and each model says how far it has been checked. The [user guide](docs/user-guide.md) tours every view.

## Data and method

Data: SkillCorner Open Data for matches 1925299 (Brisbane Roar v Perth Glory) and 1996435 (Sydney FC v Adelaide United): tracking at 10 Hz, 3D pose at 25 Hz with a per-joint error estimate, Dynamic Events and phases of play. Files are downloaded at a pinned revision and verified by hash. No video or outside football data is used.

Method: pose is joined to tracking by period and timestamp, and gaps stay missing. Joints with error estimates above 15 cm are excluded, and facing is unresolved when signals disagree. Pose models are compared with tracking-only models (damped constant velocity for movement, conditional logit for pass targets) on identical samples. Hypotheses and success criteria were fixed before results. Each model trains on one match and tests on the other, with 95% intervals from a block bootstrap.

## Results

| Test (held-out 1925299 / 1996435) | Pre-registered verdict | Effect of adding pose |
|---|---|---|
| Pose coverage | descriptive | 98.3 % of camera-detected player-frames have pose; facing resolved in 97.5 % |
| Direction change > 45° within 1 s (torso facing) | **not met** | log-loss −0.0004 [−0.0009, +0.0001] / −0.0007 [−0.0012, −0.0002] |
| Displacement error at 1–2 s | **met, small** | about 1.0 % / 1.3 % lower |
| Reachable region at 95 % coverage | **not met** | larger at 1 s on one match; 5–6 % smaller at 1.5–2 s is post hoc only |
| Pass target, head 0.3 s before release | **met** | top-1 accuracy 0.33 → 0.55 / 0.32 → 0.49; +0.43 / +0.44 log-likelihood per pass |
| Same, earlier decision times (exploratory) | not pre-registered | about a third of the gain remains at 1.0 s, a tenth at 1.5 s |

- **Movement:** orientation adds little once velocity and acceleration are known. The primary test, predicting sharp turns, fails on one match.
- **Pass target:** head direction is a strong but late cue, mostly in the last half-second. It is not evidence of scanning or awareness.
- **Layers:** the one-second reach ring held 95.7 % and 94.1 % of real positions in the held-out match (target 95 %). The other layer checks are descriptive; see [research](docs/research.md).

## Reproduce

Requires Python 3.11 or newer, about 3 GB of disk and network access. The pipeline needs a clean git commit, because every record names it.

```bash
python scripts/research/run_pose_evidence.py
```

It verifies the pinned archives (about 1.3 GB of pose data), builds and validates the full store, audits pose retention, runs the experiments and writes post-match reports. It stops at the first failure. Results go to the gitignored `outputs/experiments/` and `outputs/reports/`; compare them with the table above. Run the tests separately:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Limitations

Two matches from one league give internal validation only. Pose covers camera-detected players only (58 % and 66 % of tracked player-frames). Facing checks measure estimator consistency, and calibrated turn-cost parameters are not biomechanics. Every pose metric is experimental. Body-load flags mark actions to review; they do not predict injury.

## Documentation and licence

- [Documentation index](docs/README.md): getting started, user guide, architecture, data, methods, research, API, development, troubleshooting, FAQ.
- Licence: [MIT](LICENSE.md) for the original code. SkillCorner data and third-party files keep their own terms ([NOTICE](NOTICE.md)).
- Data: [SkillCorner Open Data](https://github.com/SkillCorner/opendata) and the SkillCorner body-pose dataset on Hugging Face (`SkillCorner/opendata-bodypose`).
