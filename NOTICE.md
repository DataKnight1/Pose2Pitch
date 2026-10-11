# Notice

The [MIT licence](LICENSE.md) covers this project's original source code only.

- **SkillCorner data** (tracking, events, phases of play, body pose) remains subject to
  SkillCorner's own terms. It is downloaded by `scripts/download_data.py`, verified
  against the pinned upstream revision, and never committed or relicensed here.
- **SkillCorner reader pages** in `web/readers/` are SkillCorner's own tools, copied
  unchanged under their MIT licence (`web/readers/LICENSE`).
- **Vendored libraries** in `web/js/vendor/` (Three.js, Lucide) keep their own licences,
  which are included next to them.
- **Optional club and player images** that a user supplies locally are display-only,
  gitignored, and not covered or relicensed by this project.
