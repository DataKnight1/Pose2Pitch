# Team Pose Playback v1

## Lineage and Contract

Source: configured SkillCorner bodypose archives only. `pose_skeletons.joints_json`
contains all source joint records, including world XYZ in metres, per-joint
`p90_mae_cm`, nulls and additional provider fields, without coordinate rounding.
Skeletons retain every source player entry at the supplied 25 Hz rate, including
null posture. Metrics retain every nonempty joint observation, as before; an entry
with no joints has no derived metric row. No stride or quality filter is allowed.
The API normalizes valid XYZ for rendering; this does not remove stored records.
Images never enter this path.

### Full-resolution storage v2

`pose_source_frames(match_id, source_member, source_line, raw_json)` retains
every nonblank JSONL source record as its original UTF-8 text, including empty
player frames and all frame/player fields. Every JSONL member in each configured
archive is processed. Invalid JSON/record structure aborts ingestion with member
and line information instead of silently skipping data. The immutable ZIP
remains the byte-for-byte source, including blank lines and archive metadata.

`pose_skeletons` retains one row per source player entry, including null/empty
joints. `pose_metrics` remains a derived table, with one row per nonempty joint
object. Empty entries must not inflate pose coverage or create readiness scores.
Null/invalid joints are preserved in storage and render as unavailable.
Existing derived metric definitions and rounding are
unchanged; original values remain in source records. Legacy array-only skeleton
JSON remains readable, but old 5 Hz stores do not satisfy the retention contract.

Both pose tables include `source_observation`: a 1-based player-entry ordinal
within a match, following sorted member name, line number and player-array order.
It counts null observations too. Metrics reference the same ordinal, not a new
metric-only sequence. Playback joins by match and this identity, so duplicate or
null frame IDs cannot multiply samples or detach their uncertainty.

For a full-source staging store created before the ordinal column was added,
`scripts/backfill_pose_lineage.py` can recover ordinals from insertion order.
Such a store must pass the complete archive audit before promotion; this is not
a migration path for an old downsampled store.

Rebuilding runs inside a transaction and must roll back on failure. A separate
database is rebuilt and audited before switching the app. Validation compares
source record text and every player skeleton against the immutable archives,
checks counts and keyed eligible metric/skeleton correspondence, and records SHA-256
hashes. No success claim is made from row totals alone.

The source audit compares each stored frame's text exactly and compares skeleton
payload multisets using a count plus the modular sum of canonical SHA-256 record
hashes (identity and complete joints). Duplicate multiplicity is retained.

The player-timeline endpoint returns every metric observation in its requested
window (formerly reduced to approximately 2 Hz). It adds `sampling:
"all_observations"` and `source_rate_hz: 25`; readiness definitions are unchanged.
The metadata first-pose timestamp comes from nonempty observations, not from the
newly retained null-pose entries.

The display uses a separate 40 ms pose clock alongside the original 100 ms
tracking timestamps. Loading windows are 15 seconds with six cached windows;
eviction only releases browser memory and never changes stored observations.
All samples in each requested window are returned. Source records with no valid
coordinates stay stored but have no drawable body.

`GET /api/matches/{id}/segment?include_pose=true` adds `pose_schema_version: "1"`
and `pose_samples`: timestamp-ordered rows with `player_id`, `period`,
`timestamp_ms`, `pose_frame`, `skeleton`, and `pose` (existing metric fields).
Samples include a 240 ms guard on both sides of the requested window, clipped
at zero. Duration remains capped at 120 seconds. No per-player network fanout.
Without include_pose the existing response is unchanged. Unsupported IDs return
404 when pose is requested. Missing metrics are null, not replaced by confidence.
Metadata adds nullable `first_pose_timestamp_ms` so initial viewing starts at the
first stored posture; tracking bounds and seeking to kickoff remain unchanged.

## Deterministic Alignment

The browser indexes samples by period and player, never by tracking frame ID.
Exact samples are copied. Between two observations no more than 240 ms apart,
XYZ is linearly blended for display only, and only for joints valid at BOTH ends.
These observations are labelled `interpolated`, with both source timestamps.
Confidence is the lower endpoint confidence; mean p90 error is the higher endpoint
error (null if either endpoint is unknown). Numeric analytics are taken from the
nearest measured sample, never calculated from interpolated display geometry.
Equal-distance ties choose the earlier sample.

Outside such an interval, only a measured sample within 120 ms may be shown,
labelled `nearest` with its age; otherwise pose is missing. No cross-period,
cross-player or long-gap interpolation, fabricated gait, or indefinite pose hold.

## Rendering and Loading

Every tracked player with eligible joints gets an articulated team-coloured body.
Bone, joint and head thickness are display geometry; positions remain measured.
Missing posture gets a flat tracking marker and `NO POSE`, not an invented body.
Coverage and low/unknown confidence counts remain visible on the pitch. Selection
does not determine whose body is rendered. Pitch and selected-player pose panel
use the same cached buffer. Network snapshots supply context/metrics, not posture
animation. Seeking keeps the previous labelled frame while loading, then replaces
tracking and all poses atomically. Async snapshots cannot erase buffered posture.

The snapshot endpoint now aligns skeletons within 120 ms and metrics within 500 ms
in the tracking frame's period, and adds nullable `skeleton_timestamp_ms` and
`skeleton_age_ms`. These replace the former 1200 ms skeleton tolerance.
No metric definition changes; no research conclusions or injury claims are added.
