# Roadmap

The path from here to the competition submission (deadline **18 December 2026**, region
**USA**, final on 24 February 2027 in Boston). The live state is in
[Issues](https://github.com/DataKnight1/Pose2Pitch/issues). Every task's status and evidence
is in the
[task register](https://github.com/DataKnight1/Pose2Pitch/blob/main/delivery/tasks.json)
(`python tools/task_register.py board`), which stays the source of truth.

## Done

- The research question has pre-registered, held-out results on both matches
  ([Research and results](Research-and-Results), [Experiments](Experiments)).
- The owner approved the pass-choice interpretation (P3-06, `fully_accepted`): a
  predictive late cue, not evidence of awareness.
- The competition README is approved, and its limits are checked in CI.
- The full pose archives validate on a fresh store, and Insights curates three
  representative pose cases per match (P5-05, issue #9).
- All 2D pitch views use one orientation, +y up (issue #10).
- The dependency licence review is done: every dependency is permissive
  ([dependency licences](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/release/DEPENDENCY_LICENCES.md)).
- Project infrastructure: CI, CodeQL, Dependabot, the release workflow, this wiki and
  the issue forms ([CI/CD](CI-CD)).

## Before submission

| Step | Who | Issue |
|---|---|---|
| Make the repository public again: the rules require it, and the wiki and code scanning need it | owner (admin) | [#6](https://github.com/DataKnight1/Pose2Pitch/issues/6) |
| Repository settings: `main` ruleset, merge commits only, wiki first page, project board, Dependabot and private reporting | owner (admin) | [#11](https://github.com/DataKnight1/Pose2Pitch/issues/11) |
| Record the one-minute pitch video (no photos or logos unless the organisers approve) | owner | [#6](https://github.com/DataKnight1/Pose2Pitch/issues/6) |
| Sign off the licence review and confirm eligibility | owner | [#6](https://github.com/DataKnight1/Pose2Pitch/issues/6) |
| Re-check the competition rules on submission day | owner | [#6](https://github.com/DataKnight1/Pose2Pitch/issues/6) |
| Move `Unreleased` in `CHANGELOG.md` under `v1.0.0`, merge, tag `v1.0.0` on `main` | owner or agent | [#6](https://github.com/DataKnight1/Pose2Pitch/issues/6) ([cutting a release](CI-CD#cutting-a-release)) |

## Open, not blocking the submission

| Item | Issue |
|---|---|
| Task-based evaluation of the app with analysts who do not know the project (P5-04) | [#8](https://github.com/DataKnight1/Pose2Pitch/issues/8) |
| Rewrite specs 06 and 23 to describe the system as built; decide how the legacy `pose_metrics` table is versioned | [#16](https://github.com/DataKnight1/Pose2Pitch/issues/16) |
| The DRS experiments EXP-004 to EXP-006 have not run, so DRS stays an unevaluated heuristic | — ([spec 10](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/10_EXPERIMENTATION.md)) |

## After the competition

Findings that are exploratory today, such as how far before release the head cue
appears, need confirmation on new matches before anyone cites them. They would get new,
pre-registered experiment versions; existing records are never edited.
