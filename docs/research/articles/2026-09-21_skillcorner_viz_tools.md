# SkillCorner Viz Tools Notes

Date: 2026-09-21

## Sources

- SkillCorner Open Data Viz Tools:
  https://skillcorner.github.io/opendata/viz_tools/
- SkillCorner Open Data GitHub repository:
  https://github.com/SkillCorner/opendata

## Useful Patterns

SkillCorner's browser-based tools focus on direct exploration of already
downloaded open-data files. Their documented tracking viewer supports full
animation playback, 2D pitch rendering, tactical overlays, Voronoi/pitch-control
style views, roster selection, and an inspector. Their dynamic-events explorer
supports event pitch maps, player comparison, filtering, and summary tables.

For this project, those patterns map to:

- a readable, all-player match layer over the existing reconstructed pitch;
- layer controls for tracking, possession, speed, and detection quality;
- player inspection that is tied to the same timestamp as playback;
- compact summary tables rather than decorative panels.

## Local Adaptation

Defensive Twin already uses FastAPI, DuckDB, vanilla JavaScript, and Canvas.
The implementation should therefore keep the no-Node/no-build constraint and
adapt the SkillCorner interaction pattern directly inside `web/js/pitch.js` and
`web/js/app.js`, using the processed DuckDB API rather than browser file drops.

The visual language should stay in the current Defensive Twin theme: dark
operator dashboard, cyan/yellow/red status accents, visible data lineage labels,
and clear missing-data behavior.

