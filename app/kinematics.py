"""Causal kinematics from 10 Hz tracking (kinematics_v1).

Velocity at t0 is the least-squares slope of x(t) and y(t) over the samples in
`[t0 - window_ms, t0]` of ONE player in ONE period. Only past samples are used, so
features at prediction time cannot see the future. The window must be complete
(no gap > 1 sampling step) or the estimate is unavailable; positions are never
interpolated to fill it. SkillCorner notes raw tracking needs smoothing; the
regression window is that smoothing. The SQL helpers reproduce the same estimator
with DuckDB `regr_slope` window aggregates for batch experiments.
"""

from __future__ import annotations

import math
from typing import Sequence

KINEMATICS_VERSION = "kinematics_v1"
DEFAULT_WINDOW_MS = 400
STEP_MS = 100


def causal_velocity(
    samples: Sequence[tuple[int, float, float]], t0: int, window_ms: int = DEFAULT_WINDOW_MS, step_ms: int = STEP_MS
) -> dict | None:
    """`samples`: `(timestamp_ms, x, y)` sorted, one player, one period."""
    window = [s for s in samples if t0 - window_ms <= s[0] <= t0]
    expected = window_ms // step_ms + 1
    if len(window) != expected or window[-1][0] != t0:
        return None
    if any(b[0] - a[0] != step_ms for a, b in zip(window, window[1:])):
        return None
    if any(v is None or not math.isfinite(v) for s in window for v in s[1:]):
        return None
    ts = [s[0] / 1000.0 for s in window]
    mean_t = sum(ts) / len(ts)
    denom = sum((t - mean_t) ** 2 for t in ts)
    vx = sum((t - mean_t) * s[1] for t, s in zip(ts, window)) / denom
    vy = sum((t - mean_t) * s[2] for t, s in zip(ts, window)) / denom
    # residual RMS of the linear fit, a noise indicator
    mx, my = sum(s[1] for s in window) / len(window), sum(s[2] for s in window) / len(window)
    res = [(s[1] - (mx + vx * (t - mean_t))) ** 2 + (s[2] - (my + vy * (t - mean_t))) ** 2 for t, s in zip(ts, window)]
    return {
        "vx": vx,
        "vy": vy,
        "speed": math.hypot(vx, vy),
        "fit_rms_m": math.sqrt(sum(res) / len(res)),
        "n": len(window),
        "kinematics_version": KINEMATICS_VERSION,
    }


def causal_velocity_sql(window_rows: int = DEFAULT_WINDOW_MS // STEP_MS) -> str:
    """DuckDB select-list fragment over a table with (player_id, period, timestamp_ms, x, y).

    Produces vx, vy and completeness columns; callers keep rows where
    `win_n = window_rows + 1 AND win_span_ms = window_rows * 100`.
    """
    w = (
        f"(PARTITION BY match_id, player_id, period ORDER BY timestamp_ms "
        f"ROWS BETWEEN {window_rows} PRECEDING AND CURRENT ROW)"
    )
    return (
        f"regr_slope(x, timestamp_ms / 1000.0) OVER {w} AS vx, "
        f"regr_slope(y, timestamp_ms / 1000.0) OVER {w} AS vy, "
        f"COUNT(*) OVER {w} AS win_n, "
        f"timestamp_ms - MIN(timestamp_ms) OVER {w} AS win_span_ms, "
        f"BOOL_AND(COALESCE(is_detected, FALSE)) OVER {w} AS win_detected"
    )
