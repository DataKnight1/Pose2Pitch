# Playback and viewer corrections (historical)

> **Archived 2026-10-10** (formerly `docs/UI_REPAIR_NOTES.md`). These notes describe one
> repair of the full-match workspace before the insight-first redesign. The workspace now
> lives in Research Lab. The current rules are spec 04 (visual truth), spec 30 (team pose
> playback), ADR-0004 (playback clock) and the quality gates in
> `docs/development/AGENT_WORKFLOW.md`. The port and screenshot paths below are as they
> were then.

Playback uses one timestamp-based playhead. It starts paused, holds the clock
while a tracking window is loading, rejects outdated responses after seeking or
switching matches, and stops at the final timestamp. Seeking into a cached window
uses the frame at or immediately before the requested timestamp. Playback does
not generate tracking or pose samples to fill gaps.

Player snapshots are refreshed without overlapping requests. Match/player/seek
changes invalidate outstanding responses. Temporal charts refresh during
playback and preserve gaps in missing pose observations.

Navigation filters the existing analytical sections. Unsupported placeholder
tabs are removed; selected-player and biomechanics tabs expose existing source
fields. Layouts support narrow screens with stacked sections, independently
scrollable rosters and review tables, and fixed-aspect canvases.

The pose renderer uses locally served Three.js and observed joint coordinates.
Camera controls only change the view. Missing joints remain absent and joint
uncertainty affects their display. These changes do not alter metric definitions
or imply medical validation.

## Verification

Run `python -m pytest -q` and `python scripts/validate_data.py`.
Browser regression tests require the optional development dependency Playwright
(`python -m pip install playwright`, then `python -m playwright install chromium`).
The public application itself needs neither Playwright nor Node/npm.

For the running app, use `python scripts/verify_ui.py --url http://127.0.0.1:8073`.
This checks playback, seeking, navigation, pose camera controls and geometry at
375/768/1440 px. It writes screenshots and a result report to `artifacts/ui/`.
Optional missing player/team images are expected to use the local fallbacks.
Screenshots provide inspection evidence; there is no historical visual baseline
for an automated visual regression comparison.
