"""Period-aware clocks for 10 Hz tracking and 25 Hz pose (docs/architecture.md).

SkillCorner `timestamp` is the match clock: period 2 restarts at 45:00 while period 1
can run past 45:00 in stoppage time, so `timestamp_ms` alone is not unique within a
match. The canonical key stays `(period, timestamp_ms)`. For a single scalar
timeline (playback, windowing) this module derives a monotonic *playback clock*:

    clock_ms = timestamp_ms + offset_ms[period]

Offsets are deterministic, derived only from each period's observed timestamp range,
and are multiples of 200 ms (the least common multiple of the 100 ms tracking and
40 ms pose sampling steps) so both sampling grids stay aligned. Period 1 has offset 0.
`clock_ms` is DERIVED and must never be stored over or presented as the match clock.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from typing import Iterable, Sequence

TRACKING_HZ = 10
POSE_HZ = 25
TRACKING_STEP_MS = 1000 // TRACKING_HZ
POSE_STEP_MS = 1000 // POSE_HZ
CLOCK_GRID_MS = 200  # lcm(TRACKING_STEP_MS, POSE_STEP_MS)
MIN_PERIOD_GAP_MS = 200
DEFAULT_MAX_INTERPOLATION_GAP_MS = 200  # docs/data.md


@dataclass(frozen=True)
class PeriodClock:
    """Observed tracking bounds of one period and its offset on the derived playback clock (docs/architecture.md)."""

    period: int
    start_timestamp_ms: int
    end_timestamp_ms: int
    offset_ms: int
    start_frame: int | None = None
    end_frame: int | None = None

    @property
    def clock_start_ms(self) -> int:
        """First playback-clock time of the period."""
        return self.start_timestamp_ms + self.offset_ms

    @property
    def clock_end_ms(self) -> int:
        """Last playback-clock time of the period."""
        return self.end_timestamp_ms + self.offset_ms

    def as_dict(self) -> dict:
        """JSON-ready description of the period clock, as returned by the API."""
        return {
            "period": self.period,
            "start_timestamp_ms": self.start_timestamp_ms,
            "end_timestamp_ms": self.end_timestamp_ms,
            "start_frame": self.start_frame,
            "end_frame": self.end_frame,
            "clock_offset_ms": self.offset_ms,
            "clock_start_ms": self.clock_start_ms,
            "clock_end_ms": self.clock_end_ms,
        }


def _ceil_to_grid(value: int, grid: int = CLOCK_GRID_MS) -> int:
    """Round `value` up to the next multiple of `grid` milliseconds."""
    return -((-value) // grid) * grid


def build_period_clocks(
    bounds: Iterable[Sequence[int | None]],
) -> tuple[PeriodClock, ...]:
    """Build clocks from `(period, start_ts, end_ts[, start_frame, end_frame])` rows.

    Rows with a null period or timestamp are ignored (pre-kick-off / half-time rows
    carry neither). Raises ValueError on duplicated periods or inverted ranges.
    """
    rows = []
    for row in bounds:
        period, start, end = row[0], row[1], row[2]
        if period is None or start is None or end is None:
            continue
        frames = (row[3] if len(row) > 3 else None, row[4] if len(row) > 4 else None)
        rows.append((int(period), int(start), int(end), *frames))
    rows.sort()
    periods = [r[0] for r in rows]
    if len(set(periods)) != len(periods):
        raise ValueError(f"duplicate periods in clock bounds: {periods}")
    clocks: list[PeriodClock] = []
    for period, start, end, start_frame, end_frame in rows:
        if end < start:
            raise ValueError(f"period {period}: end timestamp {end} precedes start {start}")
        if not clocks:
            offset = 0
        else:
            offset = _ceil_to_grid(clocks[-1].clock_end_ms + MIN_PERIOD_GAP_MS - start)
        clocks.append(
            PeriodClock(
                period,
                start,
                end,
                offset,
                None if start_frame is None else int(start_frame),
                None if end_frame is None else int(end_frame),
            )
        )
    return tuple(clocks)


def _clock_for(period: int | None, clocks: Sequence[PeriodClock]) -> PeriodClock | None:
    """The `PeriodClock` of `period`, or `None` if the period is unknown or not given."""
    if period is None:
        return None
    return next((c for c in clocks if c.period == int(period)), None)


def to_clock(period: int | None, timestamp_ms: int | float | None, clocks: Sequence[PeriodClock]) -> int | None:
    """Match clock -> playback clock. Unknown period or null time -> None."""
    clock = _clock_for(period, clocks)
    if clock is None or timestamp_ms is None:
        return None
    return int(round(timestamp_ms)) + clock.offset_ms


def from_clock(clock_ms: int | float | None, clocks: Sequence[PeriodClock]) -> tuple[int, int] | None:
    """Playback clock -> `(period, timestamp_ms)`; None outside every period."""
    if clock_ms is None or not clocks:
        return None
    value = int(round(clock_ms))
    for clock in clocks:
        if clock.clock_start_ms <= value <= clock.clock_end_ms:
            return clock.period, value - clock.offset_ms
    return None


def snap_clock(clock_ms: int | float, clocks: Sequence[PeriodClock]) -> int:
    """Clamp a playback-clock value into the nearest period (gaps snap forward)."""
    if not clocks:
        raise ValueError("no period clocks")
    value = int(round(clock_ms))
    if value <= clocks[0].clock_start_ms:
        return clocks[0].clock_start_ms
    for clock in clocks:
        if value <= clock.clock_end_ms:
            return max(value, clock.clock_start_ms)
    return clocks[-1].clock_end_ms


def periods_containing(timestamp_ms: int, clocks: Sequence[PeriodClock]) -> list[int]:
    """Periods whose match-clock range contains the timestamp (can be several)."""
    return [c.period for c in clocks if c.start_timestamp_ms <= timestamp_ms <= c.end_timestamp_ms]


def clock_windows(start_clock_ms: int, end_clock_ms: int, clocks: Sequence[PeriodClock]) -> list[tuple[int, int, int]]:
    """Split a playback-clock interval into per-period match-clock ranges.

    Returns `(period, start_timestamp_ms, end_timestamp_ms)` for each period that the
    interval touches. Ranges are not clipped to the period bounds so callers can
    apply guard bands (e.g. pose blending) symmetrically.
    """
    if end_clock_ms < start_clock_ms:
        return []
    out = []
    for clock in clocks:
        if end_clock_ms < clock.clock_start_ms or start_clock_ms > clock.clock_end_ms:
            continue
        out.append((clock.period, start_clock_ms - clock.offset_ms, end_clock_ms - clock.offset_ms))
    return out


def tracking_to_pose_frame(tracking_frame: int) -> float:
    """Documented SkillCorner relationship: `pose_frame = 2.5 * tracking_frame`."""
    return tracking_frame * (POSE_HZ / TRACKING_HZ)


def pose_to_tracking_frame(pose_frame: int) -> float:
    """Inverse of :func:`tracking_to_pose_frame`; whole only when `pose_frame % 5 == 0`."""
    return pose_frame * (TRACKING_HZ / POSE_HZ)


def interpolate_xy(
    samples: Sequence[tuple[int, float | None, float | None]],
    timestamp_ms: int,
    max_gap_ms: int = DEFAULT_MAX_INTERPOLATION_GAP_MS,
) -> dict | None:
    """Linear XY at `timestamp_ms` from one player's samples within ONE period.

    `samples` are `(timestamp_ms, x, y)` sorted by time. Returns None when the time is
    outside the samples, a bracketing coordinate is null, or the bracketing gap
    exceeds `max_gap_ms`. Exact hits are returned unflagged. Detection state is
    deliberately not interpolated.
    """
    if not samples:
        return None
    times = [s[0] for s in samples]
    index = bisect.bisect_left(times, timestamp_ms)
    if index < len(samples) and times[index] == timestamp_ms:
        _, x, y = samples[index]
        if x is None or y is None:
            return None
        return {
            "x": float(x),
            "y": float(y),
            "left_timestamp_ms": timestamp_ms,
            "right_timestamp_ms": timestamp_ms,
            "interpolated": False,
        }
    if index == 0 or index == len(samples):
        return None
    (t0, x0, y0), (t1, x1, y1) = samples[index - 1], samples[index]
    if None in (x0, y0, x1, y1) or t1 - t0 > max_gap_ms or t1 <= t0:
        return None
    a = (timestamp_ms - t0) / (t1 - t0)
    x, y = x0 + a * (x1 - x0), y0 + a * (y1 - y0)
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return {"x": x, "y": y, "left_timestamp_ms": t0, "right_timestamp_ms": t1, "interpolated": True}
