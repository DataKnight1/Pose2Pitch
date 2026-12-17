# Match data pages

Tracking and Events are part of the Pose2Pitch Research Lab. Both read the
processed competition store. The former `#/lab/readers` URL resolves to Tracking
and carries forward its match, playback clock, player and Studio return link.

## Tracking

The page reads `/meta` and short `/segment` windows in playback time with pose
omitted. Each frame supplies the original period, frame number, timestamp and
player and ball coordinates. The page shows the nearest available tracking frame
within 100 ms of a requested time, displays its actual time, and shows an empty
state for a longer gap. Scrubbing selects existing frames. An observed marker is
camera-detected according to the source flag. Dashed markers indicate positions
extrapolated by SkillCorner. Player names and kit colours are SOURCE. Time and
coordinate formatting are display normalization. The full-match replay and the
Events page can open from the currently selected sample.

## Events

`GET /api/matches/{match_id}/events` reads normalized Dynamic Events records for
a configured, processed match. The optional `period`, `event_type`, `player_id`
and `clock_ms` parameters intersect. With `clock_ms`, the period is resolved by
ADR-0004 and the query uses a ±15 s window within that period. Without a clock the
query covers the selected period or full match. `offset` defaults to 0 and `limit`
defaults to 24 with a maximum of 100. The result includes `match_id`,
`schema_version`, `total`, `event_types`, ordered `events` and a `window` object
when a clock was supplied. Rows sort by period, start time and original row number.
Events without a resolved period and timestamp remain in the store and are omitted
from the time-indexed view. The response includes event ID, type, subtype, actor,
team, start and end frames/times, existing optional SOURCE scalars and the source
fields for each returned row. Start coordinates are converted to tracking pitch
orientation using the same function as `/context`. If time or coordinates are
missing, the page leaves those values unavailable. An event can open in Tracking
or full-match Replay at its resolved playback clock.

There is no raw-file download API. Pipeline inputs remain in `data/raw/` and are
accessed by the acquisition and ingestion commands.
