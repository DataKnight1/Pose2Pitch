# Pose2Pitch

**[SkillCorner Analytics Cup 2.0] From Body Pose to Tactical Intelligence**

Pose2Pitch is an open-source football analysis product built on the two pose-enabled
SkillCorner Open Data matches. Its research engine, **Defensive Twin**, asks one
narrow question: **what does 3D body pose add beyond XY tracking?**

## Answers so far (two matches, each held out in turn)

- **Movement:** body orientation adds a small, real gain in predicting where a player
  gets to (about 1 % lower displacement error at 1–2 s). The pre-registered primary
  test, predicting sharp turns, is not met.
- **Pass target:** the ball carrier's head direction strongly predicts the teammate who
  receives the pass. The cue appears late: in an exploratory follow-up, a third of the
  gain remains 1 s before release and a tenth at 1.5 s. It is a late cue, not evidence of
  awareness (the owner's accepted interpretation).

All pose metrics are EXPERIMENTAL. Details: [Research and results](Research-and-Results).

## Where to go

| I want to | Page |
|---|---|
| Install, get the data and run the app | [Getting started](Getting-Started) |
| Fix a failed step | [Troubleshooting](Troubleshooting) |
| Understand the screens | [Using the app](Using-the-App) |
| See how it is built | [Architecture](Architecture) and [Data and lineage](Data-and-Lineage) |
| Read the method and the evidence | [Research and results](Research-and-Results) |
| Contribute | [Development workflow](Development-Workflow) and [CI/CD](CI-CD) |
| Prepare the submission | [Release and competition](Release-and-Competition) |
| Look up a metric, a table, an endpoint or an experiment | [Metrics reference](Metrics-Reference), [Data dictionary](Data-Dictionary), [API reference](API-Reference), [Experiments](Experiments) |
| Know why something was decided | [Decisions](Decisions) |
| Get a quick answer | [FAQ](FAQ) and [Glossary](Glossary) |
| See what is left before submission | [Roadmap](Roadmap) |

## The repository is the source of truth

This wiki is generated from the `wiki/` folder of the repository and published by the
`wiki` workflow, so it changes through pull requests like the code. Detailed,
normative documents live in the repository:

- [README](https://github.com/DataKnight1/Pose2Pitch/blob/main/README.md): the competition summary;
- [Documentation index](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/README.md): every specification, ADR and guide;
- [AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md): the rules for contributors and coding agents;
- [Task register](https://github.com/DataKnight1/Pose2Pitch/blob/main/delivery/tasks.json) and [execution record](https://github.com/DataKnight1/Pose2Pitch/blob/main/delivery/EXECUTION_RECORD.md): what is done, with evidence;
- [Issues](https://github.com/DataKnight1/Pose2Pitch/issues): open work and decisions.
