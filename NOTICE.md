# Notice

The [MIT licence](LICENSE.md) covers this project's original source code only.

- **SkillCorner data** (tracking, events, phases of play, body pose) remains subject to
  SkillCorner's own terms. It is downloaded by `scripts/pipeline/download_data.py`, verified
  against the pinned upstream revision, and never committed or relicensed here.
- **Vendored libraries** in `web/js/vendor/` (Three.js, Lucide) keep their own licences,
  which are included next to them.
- **The Archivo typeface** (`web/assets/fonts/`) is under the SIL Open Font License 1.1.
  Its text is in `web/assets/fonts/OFL.txt`.
- **Optional club and player images** that a user supplies locally are display-only,
  gitignored, and not covered or relicensed by this project.
