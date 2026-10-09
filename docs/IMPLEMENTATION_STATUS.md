# Implementation status

## Implemented in this starter release

- Windows one-click bootstrap (`RUN_DEFENSIVE_TWIN.bat`).
- Incremental/resumable official-source downloader.
- GitHub LFS-aware tracking download path.
- Official Hugging Face body-pose archive download path.
- Streaming JSONL/ZIP processing; pose archives do not need to be extracted.
- DuckDB normalized analytical store.
- Match/team/player metadata ingestion.
- 10 Hz tracking ingestion.
- 25 Hz body-pose derived metrics.
- 5 Hz compact skeleton store for interactive rendering (configurable).
- Generic dynamic-event and phase-of-play ingestion with preserved raw rows.
- FastAPI local service.
- Plain HTML/CSS/JavaScript dashboard; no npm/Node build required.
- 2D tactical, broadcast-style perspective, and defender-centred views.
- Player selection, ID-mapped local portraits/logos, source-authoritative full names and graceful fallbacks.
- Pose skeleton visualization and basic biomechanical geometry.
- Experimental DRS v0.1 with visible components.
- Temporal pose-readiness plot, contextual event stream, influence proxy.
- Whole-match performance review API and dashboard panel with physical-load
  metrics, pose coverage/confidence, and non-medical demo monitoring flags.
- SkillCorner-viz-inspired match layer controls for speed, possession and
  detection readability inside the existing Defensive Twin theme.
- Local asset preparation with explicit name aliases and a mapping manifest.
- Transactional removal of legacy synthetic matches; only configured SkillCorner fixtures are listed.
- Unit tests for geometry, ambiguity handling, DRS contracts and repository entry points.
- Embedded research/product/competition specification pack.

## Intentionally not claimed as complete research validation

The software is runnable infrastructure plus an analytical MVP. The following remain research work rather than implementation promises:

- external validation of DRS against coach labels;
- robust front/back body-facing disambiguation beyond the documented axis representation;
- causal claims about defensive effectiveness;
- learned action classifiers;
- validated injury prediction from longitudinal medical/workload labels;
- true physical pitch-control models;
- publication-quality statistical experiments across more pose games than are supplied;
- final competition figures and one-minute pitch video.

## Environment validation note

Both official matches are processed and pass `scripts/validate_data.py` on the
local Windows machine. Playback and Three.js pose rendering have browser checks
at mobile, tablet and desktop widths. Local assets are prepared separately from
analytical features and do not affect metric computation.
