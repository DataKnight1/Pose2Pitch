# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
with the sections required by `docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md`, and versions
follow semantic versioning. A tag `vX.Y.Z` publishes the matching section as a GitHub
release. Detailed evidence per task is in `delivery/EXECUTION_RECORD.md`.

## [Unreleased]

### Added

- The [match portal](https://dataknight1.github.io/Pose2Pitch/) combines
  3D replay, defensive layers and physical demand. GitHub Actions builds
  a simulated match for Pages and a downloadable offline viewer.

- Verified acquisition of the official SkillCorner data at a pinned revision (Git-LFS,
  upstream pose manifest and git blob checks), with a data inventory and `--pose-from`
  for locally supplied pose archives.
- Store contract v2: period-aware keys and a playback clock (ADR-0004), full-resolution
  pose with per-joint uncertainty and an archive retention audit, and source lineage.
- Analytics modules: `facing_v2` (ADR-0005), skeleton quality, reachability,
  interception and accessible space, visual access, passing opportunities and the
  post-match reachability metrics (all EXPERIMENTAL).
- Versioned derived tables with a lineage catalog (ADR-0007) and post-match reports
  with the pre-declared case-study rule `case_rule_v1`.
- Pre-registered experiments: XY reachability baseline, XY pass choice and its pose arm,
  pose coverage, and the pose movement ablation, with a gated evidence chain
  (`scripts/run_pose_evidence.py`).
- Insight-first interface: Insights, Match Studio and the Research Lab, including
  SkillCorner's own readers.
- Project infrastructure: CI checks and browser tests, CodeQL, Dependabot, a release
  workflow, the project wiki (`wiki/`), issue forms, a pull request template,
  CODEOWNERS, `SECURITY.md` and `NOTICE.md`.
- Wiki reference pages: metrics reference, data dictionary, API reference, experiments,
  decisions, FAQ and roadmap, written from the code and the records.
- A dependency licence review (`docs/release/DEPENDENCY_LICENCES.md`): every installed
  and shipped dependency is permissive.

### Changed

- `AGENTS.md` is the single contract for contributors and agents; the documentation is
  sectioned and indexed, and the architecture specifications describe the system as
  built (specs 06 and 23 still open with their original design; issue #16).
- The root `README.md` is the competition summary; the full guide is
  `docs/development/PROJECT_GUIDE.md`.
- Code standards are enforced: ruff formatting at 120 columns, docstrings and type
  annotations for all Python code, and descriptions for all JavaScript functions.
- `LICENSE.md` is the plain MIT text (detected as MIT by GitHub); the scope note moved
  to `NOTICE.md`.
- Every 2D pitch view draws +y up: the Lab's 2D pitch, its space proxy and the Analysis
  tab now match Match Studio, Insights and the 3D view (display only; checked by
  `tests/test_pitch_axes.py`).

### Fixed

- A NULL-as-zero loader defect in the movement anchors; the XY baseline was rerun as
  v02, which supersedes v01.
- Period-ambiguous time keys, attacking direction and Dynamic Events mirroring.
- The events reader lost its file on a cached reload.
- The 3D pitch's screen-reader label called blended pose bodies "measured".
- `process_data.py` silently reused a store built by an older pipeline; stale matches
  are now rebuilt.
- The Windows launcher now requires Python 3.11+ and builds the derived tables.
- After an update, a browser could reuse a stale cached JavaScript module ("does not
  provide an export named …"); the server now makes browsers revalidate every frontend
  file.

### Analytical changes

- DRS v0.3: confidence is reported but never weighted into the score; missing
  components give a null score with a named partial.
- `facing_v2` replaces the earlier facing estimate: unresolved unless consistent
  signals agree.
- Insights curation `insight_rule_v2`: the pose moments are the `case_rule_v1`
  representative case studies, never chosen by outcome.

### Reproducibility changes

- Every requirement is pinned with `==`; evidence runs record the commit, a clean
  worktree, package versions and input hashes, and run only on the full pose archives.
- The competition README limits, the documentation links and the commit message policy
  are checked in CI.
