# Local SkillCorner Readers, v1

## Source and Scope

The native Tracking Viewer and Dynamic Events Explorer are vendored unchanged
from SkillCorner/opendata (`viz_tools/`), with its MIT license. They are
byte-identical to the upstream files at the pinned revision (git blob ids checked
by `tests/test_readers.py`). They run in
same-origin iframes without Node or an external service. Optional photos and
logos are not passed to either reader.

This is a narrow exception to the no-raw-download policy in the API specification:
only four named source files for configured match IDs are readable. No directory
listing, arbitrary path parameter, upload, raw mount, or bodypose download exists.
Files remain immutable; lineage is SOURCE. Readers do not write to the processed DB.

## API Contract

`GET /api/matches/{match_id}/reader-files` returns
`{match_id, lineage: "SOURCE", files: [{kind, name, url, bytes, available}]}`.
Kinds and suffixes are fixed: metadata (`_match.json`), tracking
(`_tracking_extrapolated.jsonl`), events (`_dynamic_events.csv`), phases
(`_phases_of_play.csv`). Missing files have `bytes: null`, `available: false`.

`GET /api/matches/{match_id}/reader-files/{kind}` streams the exact source file.
Unconfigured match IDs, unknown kinds, missing files and resolved paths outside
the raw match directory return 404. No filesystem paths appear in responses.

## UI and Playback

Readers load lazily for the selected match. Tracking consumes metadata and JSONL;
Events consumes the dynamic-events CSV, including any phase columns it contains.
The separate phases CSV remains available via the manifest, not falsely presented
as an Events Explorer input. Native reader clocks/filters are independent of the
main reconstruction clock. Match changes invalidate reader state and abort pending
downloads. Native parsing errors and retry are surfaced by the integration.
The host adds an embedded-only responsive stylesheet: the Events Explorer's
filter and legend columns stack below the pitch on narrow screens. Its native
analysis tabs remain reachable in a horizontally scrollable toolbar. Upstream
HTML and source data are not modified.

Main reconstruction playback caches at most 12 one-minute windows, prefetches the
next window and guards stale seeks. Scrubbing previews time immediately, seeks
cached frames without network, and resumes on release only if previously playing.
Frame stepping is 100 ms; playback rate changes do not change source timestamps.

The initial Three.js pitch maps `(x,y,z)` to `(x,z,-y)`. Markers are XY tracking, not
estimated body pose. Only measured selected-player joints are rendered as bones;
stale snapshots over 500 ms are suppressed. Missing joints remain absent. Pose
confidence is visible and low confidence is amber. POV requires explicit resolved
facing and confidence, otherwise it shows an overview with an unavailable status.
These changes introduce no new analytics metrics or injury-prediction claims.

Team-wide bodies and revised posture alignment supersede the selected-only
rendering described above; see [Team Pose Playback v1](30_TEAM_POSE_PLAYBACK.md).
