# ADR-0004: Period-Aware Keys and a Derived Playback Clock

- **Status:** Accepted
- **Date:** 2026-10-10
- **Supersedes:** nothing; refines ADR-0001

## Context

SkillCorner `timestamp` is the match clock. Period 2 restarts at `00:45:00` while
period 1 continues into stoppage time, so `timestamp_ms` values repeat across
periods: 3,231 values in 1925299 and 1,011 in 1996435
([source audit](../../audit/SKILLCORNER_DATA_AUDIT.md) D1). The implementation keyed
segment windows, frame grouping, nearest-frame lookup, timelines and event context on
`timestamp_ms` alone, merging stoppage-time and second-half players into one frame.
The null-period rows (pre-kick-off, half-time gap) were also given `frame*100`
timestamps that collide with period 1.

## Decision

1. The canonical analytical key is `(match_id, period, timestamp_ms)` everywhere
   (already required by `06_DATA_CONTRACTS.md`). Null source time stays null.
2. A single scalar timeline uses a DERIVED playback clock:
   `clock_ms = timestamp_ms + offset_ms[period]`, with `offset_ms[1] = 0` and
   `offset_ms[p] = ceil200(clock_end[p-1] + 200 - start_timestamp[p])`.
   Offsets are multiples of 200 ms (lcm of the 100 ms tracking and 40 ms pose steps)
   so both sampling grids stay aligned. Bounds come only from observed tracking
   timestamps per period (`app/sync.py`).
3. The API accepts `period` and `timebase=match|playback`; responses carry `period`,
   `clock_ms` and `period_resolution` (`explicit`, `unique`, `playback_clock`,
   `ambiguous_earliest`, `nearest_period`). A caller that omits the period in an
   overlap window gets the documented `ambiguous_earliest` rule, flagged.
4. The browser drives the slider/cache with `clock_ms` and uses the frame's
   `(period, timestamp_ms)` for display, pose lookup and every analytical request.
   The seek box accepts `2H mm:ss`.
5. Events and phases join tracking on the globally unique 10 Hz `frame` (as in the
   upstream tutorials) and keep their own `period`.

## Alternatives considered

- **Rewrite `timestamp_ms` to be monotonic:** rejected; it would silently change a
  NORMALIZED source field and break comparison with the source.
- **Use `frame*100` as the clock:** tracking frames are contiguous, but pose frames
  live on a different clock and joining by frame IDs is forbidden by AGENTS.md rule 8
  except through explicit rate conversion; deriving from `(period, timestamp)`
  applies equally to both sources.

## Consequences

- No two moments of a match share a playback-clock value; `scripts/verify_period_clock.py`
  checks this in a real browser.
- Stores built before contract v2 still work (period read from raw JSON when the
  column is missing), but must be rebuilt to drop fabricated null-period timestamps.

## Evidence

- `tests/test_sync.py` (real 1925299 bounds), `tests/test_workspace.py`,
  `tests/test_pose_playback.py`, `tests/test_validate_data.py`.
- `artifacts/ui/period-clock-report.json`: `46:00` resolves to frame 27610
  (period 1) and `2H 46:00` to frame 30850 (period 2), 22 players each.

## Competition impact

None: deterministic transformation of permitted SkillCorner data.
