# Pose2Pitch documentation

Pose2Pitch asks what 3D body pose adds beyond XY tracking, using only SkillCorner open data for two pose-enabled A-League matches. Its research engine is Defensive Twin. These pages describe the product as it is built. The [project README](../README.md) is the short version.

## Start here

| Page | Read it to |
|---|---|
| [Getting started](getting-started.md) | Install, load sample or full data, launch the app, build the offline viewer |
| [User guide](user-guide.md) | Tour every view of the app, including accessibility and links |
| [FAQ and glossary](faq.md) | Quick answers and the meaning of the terms used |
| [Troubleshooting](troubleshooting.md) | Fix download, store, server and browser problems |

## Understand it

| Page | Read it to |
|---|---|
| [Architecture](architecture.md) | See the package layout, data flow, clocks, lineage labels and design decisions |
| [Data](data.md) | Know the data boundary, sources, hashes, store tables, missing-data rules and the facing ambiguity |
| [Methods and metrics](methods-and-metrics.md) | Look up every metric and model the app shows, with its version, lineage and limits |
| [Research](research.md) | Read the question, the pre-registered experiments, their results and how to regenerate them |

## Build on it

| Page | Read it to |
|---|---|
| [API reference](api.md) | Call the read-only HTTP API and read its error model |
| [Development](development.md) | Run the tests and linters, understand CI and the Pages deployment, and contribute |
| [Dependency licences](licences.md) | See the licence of every dependency |

## Rules of the project in one place

- Only SkillCorner competition data is used, and none of it is committed.
- Missing data stays missing, and pose uncertainty is propagated.
- Every derived metric is deterministic, versioned and labelled `SOURCE`, `NORMALIZED`, `DERIVED` or `EXPERIMENTAL`. Pose metrics stay experimental.
- Hypotheses and success criteria are fixed before results; negative results are kept.
- The body-load flag marks actions to review. It does not predict injury.
- Claims use the strongest wording the evidence supports and no stronger.
