"""Paired 10-degree running posture modes on measured samples (docs/methods-and-metrics.md)."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from pose2pitch.body.performance import HIGH_INTENSITY_MPS, MAX_REASONABLE_SPEED_MPS, SPRINT_MPS

VERSION = "running_posture_v1"
BIN_DEG = 10
MIN_CONFIDENCE = 50
POSE_TOLERANCE_MS = 20


def running_modes(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize aligned steps in chronological order, keeping the earliest example on ties."""
    counts: dict[str, Counter[tuple[int, int]]] = {"hsr": Counter(), "sprint": Counter()}
    examples: dict[tuple[str, int, int], dict[str, Any]] = {}
    steps: Counter[str] = Counter()
    for row in sorted(rows, key=lambda r: (r["period"], r["timestamp_ms"])):
        speed = row["speed_mps"]
        if speed is None or not HIGH_INTENSITY_MPS <= speed <= MAX_REASONABLE_SPEED_MPS:
            continue
        band = "sprint" if speed >= SPRINT_MPS else "hsr"
        steps[band] += 1
        pose_time = row.get("pose_timestamp_ms")
        if pose_time is None or abs(pose_time - row["timestamp_ms"]) > POSE_TOLERANCE_MS:
            continue
        values = [row.get(k) for k in ("trunk_lean_deg", "left_knee_deg", "right_knee_deg", "pose_confidence")]
        if not all(v is not None and math.isfinite(v) for v in values):
            continue
        lean, left, right, confidence = values
        if confidence < MIN_CONFIDENCE:
            continue
        bend = 180 - (left + right) / 2
        pair = (int(lean // BIN_DEG) * BIN_DEG, int(bend // BIN_DEG) * BIN_DEG)
        counts[band][pair] += 1
        examples.setdefault((band, *pair), row)

    bands = {}
    for band, histogram in counts.items():
        example = None
        count = 0
        if histogram:
            (pair, count) = histogram.most_common(1)[0]
            row = examples[(band, *pair)]
            example = {
                k: row[k]
                for k in ("period", "timestamp_ms", "pose_timestamp_ms", "pose_confidence", "source_observation")
            }
            example.update(lean_bin_deg=pair[0], bend_bin_deg=pair[1])
        bands[band] = {"steps": steps[band], "usable": sum(histogram.values()), "count": count, "example": example}
    return bands
