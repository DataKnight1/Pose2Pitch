# Pose2Pitch

**What does 3D body pose add to football tracking data?** Pose2Pitch compares XY tracking with tracking plus body orientation on two SkillCorner A-League matches. It includes a local match studio and the code to reproduce the experiments.

**Main finding:** Head direction improved pass-target prediction just before release. Torso orientation added little to short-term movement prediction. Neither result measures what a player saw.

## Run locally

Requires **Python 3.11 or newer**. Run the commands from the repository root.

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS/Linux, `.venv\Scripts\Activate.ps1` in Windows PowerShell, or `.venv\Scripts\activate.bat` in Windows Command Prompt.

```bash
python -m pip install -r requirements.txt
python scripts/download_data.py --no-pose --pose-sample
python scripts/process_data.py --pose-source sample
python -m app.server --open
```

Open [the local app](http://127.0.0.1:8000) if the browser does not open automatically. The official sample builds a **partial** store for exploring the interface. It does not reproduce the full-pose findings. On Windows, `RUN_DEFENSIVE_TWIN.bat` runs the full-data setup and starts the app.

## The question

What does body pose add beyond XY tracking? We test whether torso orientation improves short-term movement predictions and whether head direction helps identify a pass receiver. Both are predictive questions, not measures of a player's perception.

## Data

The data is SkillCorner Open Data for the two pose-enabled A-League matches:
1925299 (Brisbane Roar v Perth Glory) and 1996435 (Sydney FC v Adelaide United). It
covers tracking at 10 Hz, 3D body pose at 25 Hz with a per-joint error estimate,
Dynamic Events and phases of play. Every file is downloaded at a pinned revision and
verified by hash. No video, external tracking or scouting data is used.

## Method

The Defensive Twin engine joins 25 Hz pose to 10 Hz tracking by period and timestamp. It leaves gaps missing, excludes joints with error estimates above 15 cm, and marks facing unresolved when head and torso disagree.

We compare pose features with tracking-only models on identical samples: damped constant velocity for movement and conditional logit for pass targets. Hypotheses, metrics and success criteria were pre-registered. Each model trains on one match and tests on the other, with 95% confidence intervals from a player-by-period block bootstrap.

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

## The app

![Match Studio compares reach from tracking alone and with body orientation](artifacts/ui/ux_v2/studio-compare-1440.png)

*Match Studio: adding turn cost increases the estimated time to cover from 1.75 s to 2.01 s. The episode fails the pose-quality gate, so it is labelled “inspection only.”*

**Insights** shows the recorded verdicts and cases selected using a pre-declared rule. **Match Studio** walks an analyst through a defensive episode and labels each value by source. **Research Lab** houses the 2D and 3D replays and experiment records. The app uses Python, DuckDB, FastAPI and vanilla JavaScript.

## Reproduce the experiments

After installing the requirements above, use a clean checkout and run:

```bash
python scripts/run_pose_evidence.py
git diff -- experiments/
```

The pipeline verifies the pinned upstream archives (about 1.3 GB of pose data), builds and validates the full store, audits pose retention, runs the pre-registered experiments, and writes the post-match reports. It stops on the first failure. Compare the regenerated metrics with the committed experiment records.

Run the tests separately:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Limitations

Two matches from one league provide internal validation only. Pose covers camera-visible players (58–66% of tracked player-frames). The facing checks measure estimator consistency, and calibrated turn-cost parameters are not biomechanics. All pose metrics remain experimental.

## Data and licence

Data: [SkillCorner Open Data](https://github.com/SkillCorner/opendata) and the
SkillCorner body-pose dataset (`SkillCorner/opendata-bodypose` on Hugging Face).
Licence: [MIT](LICENSE.md) for the original code; data and third-party files keep their own
terms ([NOTICE](NOTICE.md)).

- [Project guide](docs/development/PROJECT_GUIDE.md): data guarantees, modules, all
  results, quality gates.
- [Documentation index](docs/README.md) and [experiment registry](experiments/registry.md),
  each experiment with its pre-registration and run record.
