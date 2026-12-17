"""Tracking geometry and source context for Defensive Twin snapshots."""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Any

VECTOR = tuple[float, float]
CONTEXT_VERSION = "defensive_context_v1"


def bearing(origin: VECTOR, target: VECTOR | None) -> float | None:
    """Pitch bearing from the player, with a null result for a coincident point."""
    if target is None or target == origin:
        return None
    return math.degrees(math.atan2(target[1] - origin[1], target[0] - origin[0])) % 360.0


def cover_point(target: VECTOR, goal: VECTOR | None, distance_m: float = 2.0) -> VECTOR | None:
    """The target-to-goal segment's cover point, bounded by the goal."""
    if goal is None:
        return None
    distance = math.dist(target, goal)
    if distance <= distance_m:
        return goal
    return tuple(value + (end - value) * distance_m / distance for value, end in zip(target, goal, strict=True))


def _lengths(points: list[VECTOR]) -> dict[str, float] | None:
    """Return width, depth and mean distance to the tracking centroid."""
    if not points:
        return None
    x, y = zip(*points, strict=True)
    center = (sum(x) / len(x), sum(y) / len(y))
    return {
        "width_m": max(y) - min(y),
        "depth_m": max(x) - min(x),
        "mean_radius_m": sum(math.dist(point, center) for point in points) / len(points),
    }


def _goal_side(player: VECTOR, target: VECTOR, goal: VECTOR | None) -> bool | None:
    """Test whether the player's projection lies on the target-to-goal segment."""
    if goal is None or math.dist(target, goal) == 0:
        return None
    forward = (goal[0] - target[0], goal[1] - target[1])
    relative = (player[0] - target[0], player[1] - target[1])
    projection = sum(a * b for a, b in zip(relative, forward, strict=True))
    return 0 <= projection <= sum(value**2 for value in forward)


def tactical_context(
    selected: dict[str, Any],
    actors: list[dict[str, Any]],
    ball: dict[str, Any],
    own_goal: VECTOR | None,
    target_player_id: int | None,
    phase: dict[str, Any] | None,
    engagement: dict[str, Any] | None,
) -> dict[str, Any]:
    """Describe interactions and team shape without inferring tactical assignments."""
    team_id = selected["team_id"]
    origin = selected["xy"]
    actor_by_id = {actor["player_id"]: actor for actor in actors}
    teammates = [
        actor for actor in actors if actor["team_id"] == team_id and actor["player_id"] != selected["player_id"]
    ]
    opponents = [actor for actor in actors if actor["team_id"] != team_id]
    closest = lambda actor: (math.dist(actor["xy"], origin), actor["player_id"])
    target = actor_by_id.get(target_player_id)
    carrier = actor_by_id.get(ball["possession_player_id"])
    if target is not None:
        rule = "selected_player"
    elif target_player_id is not None:
        rule = "target_not_tracked"
    elif carrier is not None and carrier["team_id"] != team_id:
        target, rule = carrier, "opponent_in_possession"
    else:
        target, rule = min(opponents, key=closest, default=None), "nearest_opponent"
    target_xy = target["xy"] if target else None
    goal_side = _goal_side(origin, target_xy, own_goal) if target_xy is not None else None
    interaction = "unavailable"
    if target is not None:
        if target["team_id"] == team_id:
            interaction = "defensive_partnership"
        elif target == carrier:
            interaction = "ball_carrier"
        elif engagement and target["player_id"] == engagement["carrier_id"]:
            interaction = "recorded_engagement_carrier"
        else:
            interaction = "off_ball_opponent"
    outfield = [
        actor
        for actor in [selected, *teammates]
        if (actor.get("position_group") or "").casefold() not in ("goalkeeper", "gk")
    ]
    # Three deepest outfield samples describe a local line segment, not a formation.
    by_depth = (
        sorted(outfield, key=lambda actor: (abs(actor["xy"][0] - own_goal[0]), actor["player_id"]))
        if own_goal is not None
        else []
    )
    line = sorted(by_depth[:3], key=lambda actor: actor["xy"][1])
    return {
        "metric_version": CONTEXT_VERSION,
        "lineage": "DERIVED",
        "interaction": interaction,
        "target_rule": rule,
        "target_player_id": target["player_id"] if target else None,
        "target_xy": target_xy,
        "target_distance_m": math.dist(origin, target_xy) if target_xy is not None else None,
        "bearing_deg": bearing(origin, target_xy),
        "goal_side": goal_side,
        "own_goal_xy": own_goal,
        "cover_point_xy": cover_point(target_xy, own_goal) if target_xy is not None else None,
        "support": [
            {"player_id": actor["player_id"], "distance_m": math.dist(origin, actor["xy"])}
            for actor in sorted(teammates, key=closest)[:3]
        ],
        "team_shape": {
            "team_id": team_id,
            "tracked": len(teammates) + 1,
            "detected": sum(bool(actor["detected"]) for actor in [selected, *teammates]),
            "outfield": _lengths([actor["xy"] for actor in outfield]),
            "deep_line_player_ids": [actor["player_id"] for actor in line],
            "deep_line_gaps_m": [math.dist(a["xy"], b["xy"]) for a, b in pairwise(line)],
        },
        "phase": phase,
        "engagement": engagement,
    }
