"""Hypothesis-driven posture, directional and contextual Defensive Readiness indices."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable

from pose2pitch.body.biomechanics import PoseProfile, PoseProfileSample
from pose2pitch.body.metrics import clamp
from pose2pitch.body.orientation import wrap_deg

READINESS_VERSION = "dri_v1"
ScoreBand = tuple[float, float]


@dataclass(frozen=True)
class ReadinessProfile:
    """Provisional targets, sensitivity widths and context weights in feature order."""

    centers: tuple[float, float, float, float]
    widths: tuple[float, float, float, float]
    weights: tuple[float, float, float, float]


FEATURES = ("mean_knee_flexion_deg", "stance_width_norm", "pelvis_height_leg_norm", "trunk_lean_deg")
GENERAL = ReadinessProfile((37, 0.60, 0.83, 14), (26, 0.30, 0.18, 19), (0.32, 0.27, 0.22, 0.19))
CONTEXTS = {
    "engagement": GENERAL,
    "pressing": ReadinessProfile((32, 0.53, 0.87, 19), (23, 0.27, 0.17, 16), (0.30, 0.22, 0.20, 0.28)),
    "containment": ReadinessProfile((43, 0.68, 0.79, 10), (27, 0.32, 0.17, 17), (0.32, 0.31, 0.21, 0.16)),
    "cover": ReadinessProfile((35, 0.60, 0.84, 13), (25, 0.29, 0.16, 16), (0.28, 0.32, 0.24, 0.16)),
    "recovery": ReadinessProfile((29, 0.51, 0.89, 15), (22, 0.24, 0.15, 17), (0.29, 0.20, 0.24, 0.27)),
}
DIRECTIONS = {"forward": 0.0, "backward": 180.0, "left": 90.0, "right": -90.0}


def _bump(value: float, center: float, width: float) -> float:
    """Return a smooth peak around the model's nominal center with non-monotone tails."""
    return 100.0 * math.exp(-0.5 * ((value - center) / width) ** 2)


def _band(value: float, radius: float | None, center: float, width: float) -> ScoreBand | None:
    """Evaluate the exact bump extremes over one feature's sensitivity radius."""
    if radius is None:
        return None
    bounds = (value - radius, value + radius)
    ends = tuple(_bump(endpoint, center, width) for endpoint in bounds)
    return min(ends), _bump(clamp(center, *bounds), center, width)


def _combine_band(weighted_bands: Iterable[tuple[float, ScoreBand | None]]) -> ScoreBand | None:
    """Aggregate component sensitivity intervals under simultaneous perturbations."""
    lower, upper = 0.0, 0.0
    for weight, band in weighted_bands:
        if band is None:
            return None
        lower += weight * band[0]
        upper += weight * band[1]
    return lower, upper


def _composite(
    profile: PoseProfile, definition: ReadinessProfile
) -> tuple[float | None, ScoreBand | None, dict[str, dict[str, Any]], float | None]:
    """Return explanatory components, full composite and explicitly partial diagnostic."""
    components: dict[str, dict[str, Any]] = {}
    available_weights = 0.0
    total = 0.0
    bands = []
    for name, center, width, weight in zip(FEATURES, definition.centers, definition.widths, definition.weights):
        value = profile["features"][name]
        quality = profile["quality"][name]
        score = _bump(value, center, width) if value is not None else None
        band = _band(value, quality["sensitivity"], center, width) if value is not None else None
        if score is not None:
            available_weights += weight
            total += weight * score
            bands.append((weight, band))
        components[name] = {
            "value": value,
            "score": score,
            "weighted_contribution": weight * score if score is not None else None,
            "weight": weight,
            "shape_center": center,
            "shape_width": width,
            "sensitivity_band": band,
            "quality": quality,
        }
    if len(bands) == len(FEATURES):
        return total, _combine_band(bands), components, None
    return None, None, components, total / available_weights if available_weights > 0 else None


def _lean_projection(profile: PoseProfile, offset_deg: float) -> tuple[float | None, float | None]:
    """Estimate lean along a selected body-relative direction, retaining its sensitivity."""
    features = profile["features"]
    forward, lateral = features["trunk_forward_lean_deg"], features["trunk_lateral_lean_deg"]
    if forward is None or lateral is None or features["torso_facing_deg"] is None:
        return None, None
    angle = math.radians(offset_deg)
    toward, across = math.cos(angle), math.sin(angle)
    errors = tuple(
        profile["quality"][name]["sensitivity"] for name in ("trunk_forward_lean_deg", "trunk_lateral_lean_deg")
    )
    sensitivity = (
        abs(toward) * errors[0] + abs(across) * errors[1] if all(error is not None for error in errors) else None
    )
    return forward * toward + lateral * across, sensitivity


def _direction(
    profile: PoseProfile,
    score: float | None,
    score_band: ScoreBand | None,
    *,
    offset_deg: float,
    horizon_s: float,
    use_absolute_bearing: bool,
) -> tuple[float | None, ScoreBand | None]:
    """Combine general posture with directional lean and a decaying turn cost."""
    lean, lean_radius = _lean_projection(profile, offset_deg)
    if score is None or lean is None:
        return None, None
    orientation_radius = profile["quality"]["torso_facing_deg"]["sensitivity"] if use_absolute_bearing else 0.0
    proximity = (1 + math.cos(math.radians(offset_deg))) / 2
    action_weight = 0.30 + 0.20 * math.exp(-horizon_s / 0.60)
    mobilization = 100.0 * proximity
    lean_score = _bump(lean, 12.0, 22.0)
    direction_score = (1 - action_weight) * score + action_weight * (0.55 * lean_score + 0.45 * mobilization)
    if orientation_radius is None:
        return direction_score, None
    if lean_radius is not None and use_absolute_bearing:
        forward = profile["features"]["trunk_forward_lean_deg"]
        lateral = profile["features"]["trunk_lateral_lean_deg"]
        lean_radius += 2 * math.sin(math.radians(min(180.0, orientation_radius)) / 2) * math.hypot(forward, lateral)
    absolute_offset = abs(wrap_deg(offset_deg))
    angle_bounds = (max(0.0, absolute_offset - orientation_radius), min(180.0, absolute_offset + orientation_radius))
    mobilization_band = tuple(50.0 * (1 + math.cos(math.radians(bound))) for bound in reversed(angle_bounds))
    band = _combine_band(
        (
            (1 - action_weight, score_band),
            (action_weight * 0.55, _band(lean, lean_radius, 12.0, 22.0)),
            (action_weight * 0.45, mobilization_band),
        )
    )
    return direction_score, band


def readiness(
    profile: PoseProfile,
    *,
    target_bearing_deg: float | None = None,
    horizon_s: float = 1.0,
    context: str = "engagement",
) -> dict[str, Any]:
    """Score biomechanical observations with transparent context and direction assumptions."""
    if context not in CONTEXTS:
        raise ValueError(f"Unknown defensive context {context!r}.")
    if not math.isfinite(horizon_s) or horizon_s <= 0:
        raise ValueError("The readiness horizon must be finite and positive.")
    if target_bearing_deg is not None and not math.isfinite(target_bearing_deg):
        raise ValueError("The target bearing must be finite when supplied.")
    descriptive, descriptive_band, components, partial = _composite(profile, GENERAL)
    context_posture, context_posture_band, context_components, context_partial = _composite(profile, CONTEXTS[context])
    canonical = {
        direction: _direction(
            profile,
            context_posture,
            context_posture_band,
            offset_deg=offset,
            horizon_s=horizon_s,
            use_absolute_bearing=False,
        )
        for direction, offset in DIRECTIONS.items()
    }
    left, right = canonical["left"], canonical["right"]
    lateral = (left[0] + right[0]) / 2 if left[0] is not None and right[0] is not None else None
    canonical["lateral"] = lateral, _combine_band(((0.5, left[1]), (0.5, right[1])))
    facing = profile["features"]["torso_facing_deg"]
    offset = wrap_deg(target_bearing_deg - facing) if target_bearing_deg is not None and facing is not None else None
    directional, directional_band = (
        _direction(
            profile,
            descriptive,
            descriptive_band,
            offset_deg=offset,
            horizon_s=horizon_s,
            use_absolute_bearing=True,
        )
        if offset is not None
        else (None, None)
    )
    contextual, contextual_band = context_posture, context_posture_band
    if target_bearing_deg is not None:
        contextual, contextual_band = (
            _direction(
                profile,
                context_posture,
                context_posture_band,
                offset_deg=offset,
                horizon_s=horizon_s,
                use_absolute_bearing=True,
            )
            if offset is not None
            else (None, None)
        )
    return {
        "metric_version": READINESS_VERSION,
        "lineage": "EXPERIMENTAL",
        "evidence_status": "hypothesis_driven",
        "descriptive_score": descriptive,
        "partial_descriptive_score": partial,
        "directional_score": directional,
        "contextual_score": contextual,
        "context_posture_score": context_posture,
        "partial_context_posture_score": context_partial,
        "directional_scores": {direction: result[0] for direction, result in canonical.items()},
        "components": components,
        "context_components": context_components,
        "context": context,
        "horizon_s": horizon_s,
        "target_bearing_deg": target_bearing_deg,
        "target_offset_deg": offset,
        "quality": {
            "status": "available" if descriptive is not None else "partial" if partial is not None else "unavailable",
            "missing_components": [name for name, component in components.items() if component["score"] is None],
            "descriptive_sensitivity_band": descriptive_band,
            "directional_sensitivity_band": directional_band,
            "contextual_sensitivity_band": contextual_band,
            "directional_sensitivity_bands": {direction: result[1] for direction, result in canonical.items()},
            "facing_status": profile["facing"]["status"],
            "orientation_confidence": profile["facing"]["orientation_confidence"],
            "normalization": profile["normalization"],
        },
    }


def readiness_timeline(
    profiles: Iterable[PoseProfileSample],
    *,
    target_bearing_deg: float | None = None,
    horizon_s: float = 1.0,
    context: str = "engagement",
    max_gap_ms: int = 45,
) -> list[dict[str, Any]]:
    """Evaluate a time series and report step changes only between contiguous measured frames."""
    timeline: list[dict[str, Any]] = []
    by_player: dict[int | None, dict[str, Any]] = {}
    for profile in profiles:
        score = readiness(profile, target_bearing_deg=target_bearing_deg, horizon_s=horizon_s, context=context)
        player_id = profile["player_id"]
        previous = by_player.get(player_id)
        contextual_score = score["contextual_score"]
        prior_score = previous["contextual_score"] if previous is not None else None
        contiguous = (
            previous is not None
            and previous["period"] == profile["period"]
            and 0 < profile["timestamp_ms"] - previous["timestamp_ms"] <= max_gap_ms
        )
        temporal_change = (
            contextual_score - prior_score
            if contiguous and contextual_score is not None and prior_score is not None
            else None
        )
        row = {
            "period": profile["period"],
            "timestamp_ms": profile["timestamp_ms"],
            "player_id": player_id,
            "movement_phase": profile["movement_phase"],
            "contextual_step_change": temporal_change,
            **score,
        }
        timeline.append(row)
        by_player[player_id] = row
    return timeline
