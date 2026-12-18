"""Demo physical-demand review layer (`demo_physical_risk_v0_1`, docs/methods-and-metrics.md).

Descriptive and non-medical: it summarizes tracking load and raises review flags; it
never diagnoses or predicts injury.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

from pose2pitch.body.metrics import clamp, distance2, safe_float

HIGH_INTENSITY_MPS = 5.5
SPRINT_MPS = 7.0
DEMAND_MPS2 = 3.5
DEMAND_VERSION = "demand_samples_v1"
DEMAND_PRECISION = 9
HIGH_ACCEL_MPS2 = 3.0
HIGH_DECEL_MPS2 = -3.0
MAX_REASONABLE_SPEED_MPS = 12.0
MIN_STEP_DT_S = 0.05
MAX_STEP_DT_S = 0.25
MODEL_VERSION = "demo_physical_risk_v0_1"


def quantile_cont(values: Iterable[float], q: float) -> float | None:
    """Linearly interpolated quantile `q` of the finite values, or `None` when there are none."""
    vals = sorted(v for v in values if v is not None and math.isfinite(v))
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = (len(vals) - 1) * clamp(q, 0.0, 1.0)
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return vals[low]
    frac = pos - low
    return vals[low] * (1.0 - frac) + vals[high] * frac


def percentile_rank(value: float | None, cohort: Iterable[float | None]) -> float | None:
    """Mid-rank percentile (0–100) of `value` within `cohort`, or `None`."""
    v = safe_float(value)
    vals = sorted(x for x in (safe_float(item) for item in cohort) if x is not None)
    if v is None or not vals:
        return None
    less = sum(1 for item in vals if item < v)
    equal = sum(1 for item in vals if item == v)
    return 100.0 * (less + 0.5 * equal) / len(vals)


def per_90(value: float | None, minutes: float | None) -> float | None:
    """Scale a total to a per-90-minutes rate; `None` without positive minutes."""
    v = safe_float(value)
    m = safe_float(minutes)
    if v is None or m is None or m <= 0:
        return None
    return v * 90.0 / m


def posture_proxy_raw(p95_trunk_lean_deg: float | None, avg_knee_angle_deg: float | None) -> float | None:
    """Raw posture-load proxy from p95 trunk lean and knee flexion (movement review, not clinical)."""
    vals = []
    trunk = safe_float(p95_trunk_lean_deg)
    knee = safe_float(avg_knee_angle_deg)
    if trunk is not None:
        vals.append(trunk)
    if knee is not None:
        # More flexion means a smaller angle. This is a movement-review proxy,
        # not a clinical interpretation.
        vals.append(clamp(180.0 - knee, 0.0, 180.0))
    return sum(vals) / len(vals) if vals else None


def weighted_percentile_score(
    percentiles: dict[str, float | None],
    weights: dict[str, float],
) -> tuple[float | None, dict[str, float | None]]:
    """Weighted mean of the available percentiles, with the rounded components used."""
    total = 0.0
    weight = 0.0
    components: dict[str, float | None] = {}
    for name, w in weights.items():
        value = safe_float(percentiles.get(name))
        components[name] = round(value, 1) if value is not None else None
        if value is None:
            continue
        total += value * w
        weight += w
    if weight <= 0:
        return None, components
    return round(total / weight, 1), components


def demo_alert_flags(row: dict[str, Any]) -> list[dict[str, str]]:
    """Non-medical review flags (small sample, high load, posture, low pose quality) for one player row."""
    flags: list[dict[str, str]] = []

    minutes = safe_float(row.get("minutes_played"))
    if minutes is not None and minutes < 15.0:
        flags.append(
            {
                "code": "SMALL_SAMPLE",
                "severity": "info",
                "message": "Short sample; compare cautiously.",
            }
        )

    distance_pct = safe_float(row.get("distance_p90_percentile"))
    hi_pct = safe_float(row.get("high_intensity_distance_p90_percentile"))
    sprint_pct = safe_float(row.get("sprint_count_p90_percentile"))
    accel_pct = safe_float(row.get("accel_decel_count_p90_percentile"))
    posture_pct = safe_float(row.get("posture_proxy_percentile"))

    if distance_pct is not None and hi_pct is not None and distance_pct >= 85.0 and hi_pct >= 75.0:
        flags.append(
            {
                "code": "HIGH_LOAD_OUTLIER",
                "severity": "watch",
                "message": "High within-match volume and high-intensity load.",
            }
        )
    if sprint_pct is not None and sprint_pct >= 85.0:
        flags.append(
            {
                "code": "SPRINT_SPIKE_DEMO",
                "severity": "watch",
                "message": "Sprint activity sits near the top of this match cohort.",
            }
        )
    if accel_pct is not None and accel_pct >= 85.0:
        flags.append(
            {
                "code": "ACCEL_DECEL_STRESS",
                "severity": "watch",
                "message": "High acceleration/deceleration exposure in this match.",
            }
        )

    pose_coverage = safe_float(row.get("pose_coverage_pct"))
    pose_conf = safe_float(row.get("avg_pose_confidence"))
    if pose_coverage is not None and pose_coverage < 35.0:
        flags.append(
            {
                "code": "LOW_POSE_COVERAGE",
                "severity": "info",
                "message": "Pose is too sparse for strong body-state interpretation.",
            }
        )
    if pose_conf is not None and pose_conf < 45.0:
        flags.append(
            {
                "code": "LOW_POSE_CONFIDENCE",
                "severity": "info",
                "message": "Pose confidence is low; review skeletons before conclusions.",
            }
        )
    if posture_pct is not None and posture_pct >= 85.0 and (pose_coverage is None or pose_coverage >= 20.0):
        flags.append(
            {
                "code": "POSTURE_PROXY_OUTLIER",
                "severity": "review",
                "message": "Pose posture proxy is high relative to this match cohort.",
            }
        )

    return flags


def summarize_tracking_samples(samples: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Distance, speed and acceleration load of one player from ordered tracking samples.

    Steps outside a plausible time step or speed are skipped rather than interpolated.
    """
    rows = sorted(
        (row for row in samples if row.get("timestamp_ms") is not None),
        key=lambda r: (int(r.get("period") or 0), int(r["timestamp_ms"])),
    )
    if not rows:
        return {
            "distance_m": 0.0,
            "minutes_played": 0.0,
            "high_intensity_distance_m": 0.0,
            "sprint_distance_m": 0.0,
            "high_intensity_count": 0,
            "sprint_count": 0,
            "max_speed_mps": None,
            "psv99_mps": None,
            "demand_accel_count": None,
            "demand_decel_count": None,
            "high_accel_count": 0,
            "high_decel_count": 0,
            "accel_load": 0.0,
            "tracking_detection_rate": None,
        }

    detected = [1.0 if row.get("is_detected") is True else 0.0 for row in rows if row.get("is_detected") is not None]
    previous_by_period: dict[int, dict[str, Any]] = {}
    previous_speed_by_period: dict[int, float] = {}
    previous_hi_by_period: dict[int, bool] = {}
    previous_sprint_by_period: dict[int, bool] = {}

    distance_m = 0.0
    hi_distance_m = 0.0
    sprint_distance_m = 0.0
    sample_seconds = 0.0
    hi_count = 0
    sprint_count = 0
    demand_accel = demand_decel = 0
    high_accel_count = 0
    high_decel_count = 0
    accel_load = 0.0
    speeds: list[float] = []

    for row in rows:
        period = int(row.get("period") or 0)
        x = safe_float(row.get("x"))
        y = safe_float(row.get("y"))
        ts = int(row["timestamp_ms"])
        prev = previous_by_period.get(period)
        if x is not None and y is not None:
            previous_by_period[period] = {"timestamp_ms": ts, "x": x, "y": y}
        if not prev or x is None or y is None:
            continue
        dt_s = (ts - int(prev["timestamp_ms"])) / 1000.0
        if dt_s < MIN_STEP_DT_S or dt_s > MAX_STEP_DT_S:
            continue
        step = distance2((x, y), (float(prev["x"]), float(prev["y"])))
        speed = step / dt_s if dt_s > 0 else None
        if speed is None or speed < 0.0 or speed > MAX_REASONABLE_SPEED_MPS:
            continue

        is_hi = speed >= HIGH_INTENSITY_MPS
        is_sprint = speed >= SPRINT_MPS
        if is_hi:
            hi_distance_m += step
        if is_sprint:
            sprint_distance_m += step
        if is_hi and not previous_hi_by_period.get(period, False):
            hi_count += 1
        if is_sprint and not previous_sprint_by_period.get(period, False):
            sprint_count += 1

        prev_speed = previous_speed_by_period.get(period)
        if prev_speed is not None:
            accel = (speed - prev_speed) / dt_s
            demand_accel += round(accel, DEMAND_PRECISION) > DEMAND_MPS2
            demand_decel += round(accel, DEMAND_PRECISION) < -DEMAND_MPS2
            if accel >= HIGH_ACCEL_MPS2:
                high_accel_count += 1
            if accel <= HIGH_DECEL_MPS2:
                high_decel_count += 1
            accel_load += abs(accel) * dt_s

        previous_speed_by_period[period] = speed
        previous_hi_by_period[period] = is_hi
        previous_sprint_by_period[period] = is_sprint
        distance_m += step
        sample_seconds += dt_s
        speeds.append(speed)

    minutes = sample_seconds / 60.0
    return {
        "distance_m": round(distance_m, 3),
        "minutes_played": round(minutes, 3),
        "distance_p90_m": round(per_90(distance_m, minutes) or 0.0, 3) if minutes > 0 else None,
        "high_intensity_distance_m": round(hi_distance_m, 3),
        "high_intensity_distance_p90_m": round(per_90(hi_distance_m, minutes) or 0.0, 3) if minutes > 0 else None,
        "sprint_distance_m": round(sprint_distance_m, 3),
        "sprint_distance_p90_m": round(per_90(sprint_distance_m, minutes) or 0.0, 3) if minutes > 0 else None,
        "high_intensity_count": hi_count,
        "sprint_count": sprint_count,
        "sprint_count_p90": round(per_90(sprint_count, minutes) or 0.0, 3) if minutes > 0 else None,
        "max_speed_mps": round(max(speeds), 3) if speeds else None,
        "psv99_mps": round(quantile_cont(speeds, 0.99), 3) if speeds else None,
        "demand_accel_count": demand_accel if speeds else None,
        "demand_decel_count": demand_decel if speeds else None,
        "high_accel_count": high_accel_count,
        "high_decel_count": high_decel_count,
        "accel_decel_count": high_accel_count + high_decel_count,
        "accel_load": round(accel_load, 3),
        "tracking_detection_rate": round(sum(detected) / len(detected), 3) if detected else None,
    }
