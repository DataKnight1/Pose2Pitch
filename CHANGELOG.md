# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and versions follow semantic versioning. A tag `vX.Y.Z` publishes the matching section as a
GitHub release.

## [Unreleased]

### Fixed

- **Launcher.** `RUN_DEFENSIVE_TWIN.bat` again starts the app at once when nothing changed since
  the last setup, and records each successful setup. The 1.0.0 restructure had dropped both steps.

## [v1.0.0] - 2026-12-18

First public release, submitted to the SkillCorner Analytics Cup 2.0.

### Added

- **Film page.** A 36-second film of the main views at `/film/`, captured from the simulated
  demo, with an original synthesised score and an on-screen transcript.
- **Calibrated demo match.** The public demo plays a seeded 6.5-minute simulated match between
  invented teams. Its movements, detection gaps and pose uncertainty are calibrated on aggregate
  statistics of the real data.
- **Published results snapshot.** The aggregate experiment results ship with the code, so a fresh
  clone and the demo show them. A new research run replaces the snapshot.
- **Match page.** A 3D pitch with SkillCorner tracking and measured body pose for both
  pose-enabled matches, with switchable layers: threat squares, space control, one-second
  reach rings, pass arcs with SkillCorner's threat values, and body-load flags. A live
  statistics drawer follows the match clock.
- **Duels.** Every defensive duel with a cinematic view of its start and the most similar
  duels of the match.
- **Replay and pose.** Full-match replay with the measured skeletons and their
  uncertainty; missing pose stays missing.
- **Defensive Twin.** Synchronized posture, space and visual-access layers for one
  moment, with the held-out research models applied to the engagement.
- **Physical demands, Models and evidence, Source data, Findings and Tactical board**
  views, each labelling values as source, derived or experimental.
- **Research pipeline.** Pre-registered experiments on what body pose adds to XY
  tracking, regenerated end to end by `scripts/research/run_pose_evidence.py` from
  hash-verified SkillCorner open data.
- **Static match viewer** with a synthetic match, deployed to GitHub Pages, and an
  offline build (`scripts/portal/build_portal.py`).
- Documentation in `docs/`: getting started, user guide, architecture, data, methods and
  metrics, research, API and development.

### Changed

- The code is one package, `pose2pitch/`, organised by domain (`data`, `body`, `space`,
  `match`, `twin`, `research`, `api`, `portal`); scripts are grouped by role under
  `scripts/` (`pipeline`, `research`, `portal`, `checks`).
- Experiment records, reports, audits, screenshots and logs are generated into the
  gitignored `outputs/` folder instead of being committed.
