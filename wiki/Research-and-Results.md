# Research and results

## Question

What does 3D body pose add beyond XY tracking, in two concrete tests?

1. **Movement:** does body orientation help predict where a player gets to in the next
   0.5–2 s?
2. **Pass target:** does the ball carrier's head direction help predict which teammate
   receives the pass?

## Method

- **Baselines first.** A damped constant-velocity movement model with a calibrated
  reachable region, and a conditional-logit pass-target model on decision-time geometry
  (distance, progression, pass-line margin, receiver advantage).
- **Pose added on identical samples.** The same anchors and decisions, with and
  without the pose features.
- **Pre-registered.** Hypotheses, metrics and success criteria were committed before any
  full-pose result existed and were not changed afterwards.
- **Held out.** Every model is trained on one match and tested on the other; 95 %
  intervals come from a block bootstrap over player and period.

## Results

| Experiment | Verdict | Effect of pose (held-out 1925299 / 1996435) |
|---|---|---|
| [Pose coverage](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pose_coverage_v01/README.md) | descriptive | 98.3 % of camera-detected player-frames have pose; facing resolved in 97.5 % |
| [Movement ablation](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pose_reachability_ablation_v01/README.md): sharp turns | not met | log-loss −0.0004 [−0.0009, +0.0001] / −0.0007 [−0.0012, −0.0002] |
| Movement ablation: displacement at 1–2 s | met, small | about 1.0 % / 1.3 % lower error |
| Movement ablation: reachable region | not met | 5–6 % tighter at 1.5–2 s is post-hoc only |
| [Pass target, head 0.3 s before release](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_pass_choice_xy_v01/README.md) | met | top-1 0.33 → 0.55 / 0.32 → 0.49 |
| Same, earlier decision times | exploratory | a third of the gain remains at 1.0 s, a tenth at 1.5 s |

The tracking-only baselines are in the [XY reachability baseline](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/exp_20261010_reachability_xy_baseline_v02/README.md)
and the first sections of the pass-choice record.

## What it means, and what it does not

- Body orientation adds little to short-term movement prediction once velocity and
  acceleration are known.
- Head direction predicts the pass target mostly as the pass is played: a late cue,
  not evidence of scanning or awareness.
- Two matches from one league; camera-visible players only; predictive, not causal;
  nothing measures perception. Every pose metric stays EXPERIMENTAL.

The full list, including superseded runs, is the
[experiment registry](https://github.com/DataKnight1/Pose2Pitch/blob/main/experiments/registry.md).
How records are kept: [spec 11](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/11_EXPERIMENT_STORE.md).
