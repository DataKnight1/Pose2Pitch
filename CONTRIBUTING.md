# Contributing

Thank you for contributing to Defensive Twin.

## Before starting

Read `AGENTS.md`, the competition rules specification and the relevant data/metric docs. Open an issue for material analytical or architectural changes.

## Pull requests

A PR should be small enough to review, include tests, and update docs when semantics change. For metric changes, include an experiment/ADR reference.

## Data policy

Do not commit SkillCorner raw data or external football data/assets. Synthetic test fixtures must not reveal restricted/private data and should be minimal.

## Code quality

Run lint, formatting, type checks, tests and relevant frontend checks. New geometry/metric logic requires unit tests.

## Analytical integrity

Retain negative experiment results, disclose assumptions, avoid target leakage and do not present heuristic metrics as validated facts.
