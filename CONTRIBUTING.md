# Contributing

Thank you for contributing to Pose2Pitch (research engine: Defensive Twin).

## Before starting

Read [`AGENTS.md`](AGENTS.md). It holds the rules for humans and coding agents alike:
competition data boundary, scientific integrity, engineering and the definition of
done. Then follow the [agent workflow](docs/development/AGENT_WORKFLOW.md) and find
the relevant documents in the [documentation index](docs/README.md). Open an issue
for material analytical or architectural changes.

## Pull requests

- Keep a PR small enough to review.
- Include tests, and update the specifications in the same change when semantics
  change.
- Reference the task id from `delivery/tasks.json`.
- A metric change needs a new metric version, plus an experiment or an ADR.
- Run the quality gates listed in the workflow; CI runs the same ones.

## Data policy

- Do not commit SkillCorner raw data, processed stores, or external football data or
  assets.
- Synthetic test fixtures must be minimal and must not reveal restricted or private
  data.

## Analytical integrity

- Keep negative experiment results and never edit a pre-registration after results
  exist.
- Disclose assumptions and avoid target leakage.
- Do not present heuristic metrics as validated facts.
