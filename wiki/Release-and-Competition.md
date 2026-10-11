# Release and competition

## Analytics Cup requirements

| Requirement | Where it stands |
|---|---|
| Only SkillCorner competition data | met: verified sources only, nothing external |
| Public GitHub repository with an open-source licence | met: public, MIT |
| `README.md` of at most 1000 words and 2 figures/tables | met, enforced in CI |
| Reproducible from clean setup instructions | met: [Getting started](Getting-Started) |
| One-minute pitch video | to do |
| Submission deadline | 18 December 2026 |

The full checklist, assessed with evidence, is
[release readiness](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/release/RELEASE_READINESS.md).
The rules as captured for this project: [spec 01](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/01_COMPETITION_RULES.md)
and the [submission checklist](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/20_SUBMISSION_CHECKLIST.md).

## Remaining human items

Tracked as issues with the `human-review` and `decision` labels: region and eligibility,
the pitch video, licence review, the final rules check, the analyst study (P5-04) and
the pass-choice interpretation (P3-06).

## Release plan

| Version | Content |
|---|---|
| v0.x | development milestones (see `CHANGELOG.md`) |
| v1.0.0 | the competition submission |

## Competition freeze

1. Stop feature work.
2. Run a full clean-room reproduction (`scripts/run_pose_evidence.py`).
3. Check the competition rules again.
4. Freeze the data and configuration hashes.
5. Generate the headline artifacts.
6. Check the README limits (`python tools/release_check.py --competition-readme README.md`).
7. Tag `v1.0.0` (see [CI/CD](CI-CD)).
8. Archive the release manifest.
