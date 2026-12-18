"""Compose synchronized posture, space and visual-access layers for a snapshot."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from pose2pitch.body.biomechanics import PoseObservation, posture, posture_series
from pose2pitch.twin.defensive_context import bearing
from pose2pitch.twin.defensive_vision import (
    VisualPlayer,
    VisualSample,
    awareness_adjusted_influence,
    collective_visual_access,
    target_visual_access,
    visual_history,
    visual_intelligence,
)
from pose2pitch.data.pose_playback import normalized_joints
from pose2pitch.body.readiness import readiness
from pose2pitch.space.spatial_intelligence import (
    SpatialPlayer,
    compare_targets,
    directional_reachability,
    lane_comparison,
    pitch_surfaces,
    region_summary,
)
from pose2pitch.twin.twin_research import empirical_readiness
from pose2pitch.space.visual_access import head_estimate

_CONTEXT = {
    "pressing": "pressing",
    "counter_press": "pressing",
    "recovery_press": "recovery",
    "pressure": "containment",
}


def _visual_timeline(
    history: list[dict[str, Any]],
    athletes: dict[int, dict[str, Any]],
    observer_id: int,
    target_id: int | None,
) -> dict[str, Any]:
    """Track head rotation and target access at native pose samples using causal tracked geometry."""
    samples = []
    for row in history:
        head = head_estimate(row["joints"])
        tracked = row.get("xy_observations", {})
        access = None
        if head and observer_id in tracked and target_id in tracked:
            velocity = row.get("velocity_xy_mps")
            players = [
                VisualPlayer(
                    pid,
                    athletes[pid]["team_id"],
                    xy[:2],
                    head if pid == observer_id else None,
                    speed_mps=math.hypot(*velocity) if pid == observer_id and velocity else None,
                    detected=xy[2],
                )
                for pid, xy in tracked.items()
                if pid in athletes
            ]
            by_id = {player.player_id: player for player in players}
            target = by_id.get(target_id)
            if target:
                access = target_visual_access(by_id[observer_id], target, players)
        samples.append(VisualSample(row["period"], row["timestamp_ms"], head["head_deg"] if head else None, access))
    return visual_history(samples)


def _threat_weights(
    grid: list[list[float]],
    actors: list[dict[str, Any]],
    team_id: int,
    own_goal: tuple[float, float] | None,
) -> list[float] | None:
    """Give weight to detected opponents, with a second distance decay towards goal."""
    threats = [actor["xy"] for actor in actors if actor["team_id"] != team_id and actor["detected"]]
    if not threats or not len(grid):
        return None
    points = np.asarray(grid)
    nearest = np.linalg.norm(points[:, None] - np.asarray(threats), axis=2).min(axis=1)
    weights = np.exp(-nearest / 8.0)
    if own_goal is not None:
        weights *= np.exp(-np.linalg.norm(points - own_goal, axis=1) / 30.0)
    return weights.tolist()


def _spatial_analysis(
    players: list[SpatialPlayer],
    selected: SpatialPlayer,
    frame: dict[str, Any],
    cell_m: float,
) -> dict[str, Any]:
    """Compose pitch surfaces, cover and lane models on the same actor roster."""
    match, tactical = frame["match"], frame["tactical"]
    length, width = match["pitch_length_m"], match["pitch_width_m"]
    horizon = frame["horizon_ms"] / 1000
    spatial = pitch_surfaces(players, length, width, horizon, cell_m, selected.player_id, selected.team_id)
    spatial["boundaries"] = directional_reachability(selected, horizon)
    cover = tactical["cover_point_xy"]
    if cover is not None:
        comparison = compare_targets([selected], [cover], horizon, selected_player_id=selected.player_id)
        actor = comparison["individual"] or {}
        spatial["cover_point"] = {
            "xy": cover,
            **{
                key: actor.get(key, [None])[0]
                for key in ("tracking_arrival_s", "pose_arrival_s", "arrival_difference_s")
            },
        }
    else:
        spatial["cover_point"] = None
    ball = frame["ball"]
    lane_target = tactical["target_xy"]
    lane_origin = ball["xy"] if ball["detected"] else None
    if lane_origin is not None and lane_target is not None and math.dist(lane_origin, lane_target) < 1:
        lane_target = cover
    spatial["lane"] = lane_comparison(players, lane_origin, lane_target, selected.team_id, horizon)
    regions = {}
    if spatial["grid_xy"] and tactical["own_goal_xy"] is not None:
        xmin, xmax = (-length / 2, 0) if tactical["own_goal_xy"][0] < 0 else (0, length / 2)
        areas = {
            "half": (-width / 2, width / 2),
            "centre": (-width / 6, width / 6),
            "near": (-width / 2, -width / 6),
            "far": (width / 6, width / 2),
        }
        regions = {
            key: region_summary(spatial, (xmin, ymin, xmax, ymax), selected.team_id)
            for key, (ymin, ymax) in areas.items()
        }
    spatial["defensive_half"] = regions.get("half")
    spatial["regions"] = regions
    if selected.velocity is not None:
        spatial["constant_velocity_endpoint_xy"] = tuple(
            point + horizon * v for point, v in zip(selected.xy, selected.velocity, strict=True)
        )
    return spatial


def analyze_snapshot(
    frame: dict[str, Any],
    latest: dict[int, dict[str, Any]],
    history: list[dict[str, Any]],
    cell_m: float,
) -> dict[str, Any]:
    """Compute on-demand surfaces against the same roster, using only observations available at the frame."""
    pid = frame["selected_player_id"]
    tactical, actors = frame["tactical"], frame["actors"]
    selected = next(actor for actor in actors if actor["player_id"] == pid)
    soi = latest.get(pid)
    direction = bearing(selected["xy"], tactical["cover_point_xy"])
    if direction is None:
        direction = tactical["bearing_deg"]
    context = _CONTEXT.get((tactical["engagement"] or {}).get("event_subtype"), "engagement")
    horizon_s = frame["horizon_ms"] / 1000
    observations = [
        PoseObservation(row["period"], row["timestamp_ms"], row["joints"], pid, row.get("velocity_xy_mps"))
        for row in history
    ]
    profiles = posture_series(observations, target_bearing_deg=direction)
    profile = profiles[-1] if soi is not None and profiles else posture(None)
    visual_players, spatial_players = [], []
    for actor in actors:
        aid, team_id = actor["player_id"], actor["team_id"]
        row = latest.get(aid)
        joints = row["joints"] if row else None
        biomech = profile if aid == pid else posture(joints)
        score = readiness(
            biomech,
            target_bearing_deg=direction if aid == pid else None,
            horizon_s=horizon_s,
            context=context if aid == pid else "engagement",
        )
        if aid == pid:
            focal_readiness = score
        facing = biomech["facing"]
        spatial_players.append(
            SpatialPlayer(
                aid,
                team_id,
                actor["xy"],
                actor["velocity"],
                actor["acceleration"],
                facing["facing_deg"],
                facing["orientation_confidence"],
                score["directional_scores"],
            )
        )
        visual_players.append(
            VisualPlayer(
                aid,
                team_id,
                actor["xy"],
                head_estimate(joints),
                facing["facing_deg"],
                math.hypot(*actor["velocity"]) if actor["velocity"] else None,
                actor["detected"],
            )
        )
    spatial_player = next(player for player in spatial_players if player.player_id == pid)
    observer = next(player for player in visual_players if player.player_id == pid)
    spatial = _spatial_analysis(spatial_players, spatial_player, frame, cell_m)
    grid = spatial["grid_xy"]
    weights = _threat_weights(grid, actors, observer.team_id, tactical["own_goal_xy"])
    ball_xy = frame["ball"]["xy"] if frame["ball"]["detected"] else None
    vision = visual_intelligence(observer, visual_players, grid, ball_xy, weights)
    vision["team"] = collective_visual_access(
        [player for player in visual_players if player.team_id == observer.team_id], visual_players, grid, weights
    )
    vision["history"] = _visual_timeline(
        history, {a["player_id"]: a for a in actors}, pid, tactical["target_player_id"]
    )
    influence = (spatial["individual"] or {}).get("pose_influence")
    if influence is not None:
        vision["access_adjusted_influence"] = awareness_adjusted_influence(influence, vision["p_visible"])
    source_joints = soi["joints"] if soi else None
    timeline = [
        {
            "timestamp_ms": row["timestamp_ms"],
            "score": readiness(item, target_bearing_deg=direction, horizon_s=horizon_s, context=context)[
                "contextual_score"
            ],
        }
        for row, item in zip(history, profiles, strict=True)
    ]
    return {
        **frame,
        "pose": {
            "status": "available" if source_joints else "unavailable",
            "timestamp_ms": soi["timestamp_ms"] if soi else None,
            "pose_frame": soi["pose_frame"] if soi else None,
            "age_ms": frame["timestamp_ms"] - soi["timestamp_ms"] if soi else None,
            "joints": normalized_joints(source_joints),
            "profile": profile,
        },
        "readiness": {
            **focal_readiness,
            "timeline": timeline,
            "empirical": empirical_readiness(frame, selected, profile, source_joints, direction),
        },
        "spatial": spatial,
        "vision": vision,
    }
