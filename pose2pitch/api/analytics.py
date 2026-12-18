"""EXPERIMENTAL analytical endpoints. Bounded: one frame per request.

Every response carries schema/model versions, lineage, quality and limitations. Missing
evidence yields explicit `status: unavailable` with a reason, never a fabricated value.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Query

from pose2pitch.config import ROOT, SETTINGS
from pose2pitch.data import derived_store
from pose2pitch.match import episodes
from pose2pitch.match import insights
from pose2pitch.match import reports
from pose2pitch.data.db import connect, database_path
from pose2pitch.match.frame_state import frame_state
from pose2pitch.space.interception import BallParams, PlayerState, accessible_space, pitch_grid, territorial_value
from pose2pitch.space.opportunities import awareness_metrics, passing_options
from pose2pitch.body.orientation import FacingPolicy, resolve_facing
from pose2pitch.space.pitch_geometry import attack_sign
from pose2pitch.space.reachability import MotionParams, PoseParams, pose_reach_boundaries, reachable_disk
from pose2pitch.data.services import SCHEMA_VERSION, _pose_source, require_configured_match
from pose2pitch.space.visual_access import VisionParams, head_estimate, target_access, vision_map

# JSON routes return plain documents whose schemas are specified in docs/spec/;
# `response_model=None` keeps their return annotations without adding Pydantic validation.
router = APIRouter(prefix="/api")
Timebase = Literal["match", "playback"]
RESEARCH = SETTINGS.get("research", {})
FACING_POLICY = FacingPolicy.from_config(RESEARCH.get("facing_resolver"))
_reach = RESEARCH.get("reachability_display", {})
MOTION = MotionParams(
    _reach.get("reaction_s", 0.2), _reach.get("max_accel_mps2", 7.0), _reach.get("max_speed_mps", 8.0)
)
_ball = RESEARCH.get("ball", {})
BALL = BallParams(speed_mps=_ball.get("speed_mps", 15.0), contest_margin_s=_ball.get("contest_margin_s", 0.25))
_va = {k: v for k, v in RESEARCH.get("visual_access", {}).items() if k in VisionParams.__dataclass_fields__}
VISION = VisionParams(**_va)
LIMITS = {
    "reachability": [
        (
            "EXPERIMENTAL: reach_xy_v1 parameters are coverage calibrations at 1 s "
            "(held-out coverage 95.7 %/94.1 %), not "
            "physiology; coverage differs at other horizons."
        ),
        "Pose-conditioned region (additive_turn) uses uncalibrated turn parameters; shown only with resolved facing.",
    ],
    "space": [
        (
            "EXPERIMENTAL: arrival-time model with a constant-speed ball; value is a geometric progression proxy, not "
            "threat."
        )
    ],
    "vision": [
        (
            "EXPERIMENTAL estimate of geometric visual access from head geometry; not observed gaze, attention or "
            "perception."
        ),
        "Field-of-view constants are project assumptions (WOG-inspired), not calibrated.",
    ],
    "options": [
        (
            "Options are built from the frame state only (outcome-independent). "
            "An option outside the estimated field of "
            "view is not a confirmed missed opportunity."
        )
    ],
}


def _envelope(state: dict, kind: str, **extra: Any) -> dict[str, Any]:
    """Common response envelope of the analytical endpoints: time keys, lineage and limitations."""
    return {
        "schema_version": SCHEMA_VERSION,
        "match_id": state["match_id"],
        "period": state["period"],
        "period_resolution": state["period_resolution"],
        "timestamp_ms": state["timestamp_ms"],
        "clock_ms": state["clock_ms"],
        "frame": state["frame"],
        "lineage": "EXPERIMENTAL",
        "limitations": LIMITS[kind],
        **extra,
    }


def _state_of(p: dict, with_facing: bool = False) -> PlayerState:
    """`PlayerState` of a tracked player, with facing_v2 resolved from the joints when requested."""
    facing = resolve_facing(p.get("joints"), FACING_POLICY)["facing_deg"] if with_facing else None
    return PlayerState(p["player_id"], (p["x"], p["y"]), tuple(p["velocity"]) if p.get("velocity") else None, facing)


def _load(match_id: int, timestamp_ms: int, period: int | None, timebase: str) -> tuple[dict, dict]:
    """Frame state at the requested time plus the match facts the endpoints need (pose source, players, pitch)."""
    require_configured_match(match_id)
    with connect() as con:
        state = frame_state(con, match_id, timestamp_ms, period, timebase)
        meta = {
            "pose_source": _pose_source(con, match_id),
            "player_ids": {
                int(r[0]) for r in con.execute("SELECT player_id FROM players WHERE match_id=?", [match_id]).fetchall()
            },
            "pitch_length": float(
                con.execute("SELECT pitch_length FROM matches WHERE match_id=?", [match_id]).fetchone()[0]
            ),
            "pitch_width": float(
                con.execute("SELECT pitch_width FROM matches WHERE match_id=?", [match_id]).fetchone()[0]
            ),
        }
    return state, meta


def _player(state: dict, meta: dict, player_id: int) -> dict | None:
    """Tracked state of a known player; None when the player is not on the pitch at this frame."""
    if player_id not in meta["player_ids"]:
        raise KeyError(f"Unknown player {player_id} for match {state['match_id']}")
    return state["players"].get(player_id)


def _not_tracked(out: dict) -> dict:
    """Mark a response unavailable because the player is not tracked at this frame."""
    out.update(status="unavailable", reason="player_not_tracked_at_frame")
    return out


def _pose_boundary(
    p: dict, facing: float, horizon_s: float, pose: PoseParams, directions: int = 36
) -> list[list[float]]:
    """Outer boundary of {x: T_xy(x) + T_turn(x) <= h} sampled along rays from the drift centre."""
    vx, vy = p["velocity"]
    return pose_reach_boundaries([(p["x"], p["y"], vx, vy, facing)], horizon_s, MOTION, pose, directions)[0]


@router.get("/matches/{match_id}/players/{player_id}/reachability", response_model=None)
def reachability(
    match_id: int,
    player_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
    horizon_ms: int = Query(1000, ge=200, le=3000),
) -> dict[str, Any]:
    """Reachable region of a player at one frame: XY disk and, with resolved facing, the pose region (EXPERIMENTAL)."""
    state, meta = _load(match_id, timestamp_ms, period, timebase)
    p = _player(state, meta, player_id)
    h = horizon_ms / 1000.0
    out = _envelope(
        state,
        "reachability",
        player_id=player_id,
        horizon_ms=horizon_ms,
        model_versions={"xy": "reach_xy_v1", "pose": "reach_pose_v1", "facing": "facing_v2"},
        params={
            "xy": vars(MOTION) if hasattr(MOTION, "__dict__") else MOTION.__dict__,
            "provenance": _reach.get("provenance"),
        },
        calibrated_horizon=horizon_ms == _reach.get("calibrated_horizon_ms", 1000),
        xy={"status": "unavailable"},
        pose={"status": "unavailable"},
        pose_source=meta["pose_source"],
    )
    if p is None:
        out["xy"]["reason"] = out["pose"]["reason"] = "player_not_tracked_at_frame"
        return _not_tracked(out)
    if p.get("velocity") is None:
        out["xy"]["reason"] = "incomplete_velocity_window"
        return out
    (cx, cy), radius = reachable_disk((p["x"], p["y"]), p["velocity"], h, MOTION)
    out["xy"] = {
        "status": "available",
        "centre": [cx, cy],
        "radius_m": radius,
        "position": [p["x"], p["y"]],
        "velocity": p["velocity"],
    }
    facing = resolve_facing(p.get("joints"), FACING_POLICY)
    out["facing"] = {
        k: facing[k] for k in ("status", "facing_deg", "orientation_confidence", "resolution_method", "reasons")
    }
    if facing["status"] != "resolved":
        out["pose"]["reason"] = "facing_unresolved" if p.get("joints") else "pose_missing"
        return out
    pose = PoseParams()
    out["pose"] = {
        "status": "available",
        "variant": "additive_turn",
        "params": vars(pose) if hasattr(pose, "__dict__") else pose.__dict__,
        "boundary": _pose_boundary(p, facing["facing_deg"], h, pose),
        "calibrated": False,
    }
    return out


@router.get("/matches/{match_id}/space", response_model=None)
def space(
    match_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
    cell_m: float = Query(3.0, ge=2.0, le=10.0),
) -> dict[str, Any]:
    """Accessible and valued space of both teams at one frame on a grid (interception_v1, EXPERIMENTAL)."""
    state, meta = _load(match_id, timestamp_ms, period, timebase)
    out = _envelope(
        state, "space", model_version="interception_v1", reach_model="reach_xy_v1", cell_m=cell_m, status="unavailable"
    )
    side = state["possession_side"]
    if side is None or state["ball"] is None:
        out["reason"] = "no_team_in_possession" if side is None else "ball_untracked"
        return out
    attackers = [_state_of(p) for p in state["players"].values() if p["side"] == side]
    defenders = [_state_of(p) for p in state["players"].values() if p["side"] != side]
    sign = attack_sign(next((p["attacking_side"] for p in state["players"].values() if p["side"] == side), None))
    if sign is None:
        out["reason"] = "attack_direction_unknown"
        return out
    result = accessible_space(
        (state["ball"]["x"], state["ball"]["y"]),
        attackers,
        defenders,
        meta["pitch_length"],
        meta["pitch_width"],
        MOTION,
        BALL,
        cell_m,
        value=lambda g: territorial_value(g, sign, meta["pitch_length"]),
    )
    if result["status"] != "available":
        out["reason"] = "insufficient_player_states"
        return out
    delta = result.pop("_delta")
    grid = result.pop("_grid")
    owner = np.where(delta > BALL.contest_margin_s, 1, np.where(delta < -BALL.contest_margin_s, -1, 0)).astype(int)
    xs = sorted(set(np.round(grid[:, 0], 3).tolist()))
    ys = sorted(set(np.round(grid[:, 1], 3).tolist()))
    out.update({k: v for k, v in result.items() if k not in ("model_version",)})
    out.update(
        status="available",
        attacking_side=side,
        grid={
            "x": xs,
            "y": ys,
            "owner": owner.tolist(),
            "legend": {"1": "attack first", "0": "contested", "-1": "defence first"},
        },
    )
    return out


@router.get("/matches/{match_id}/players/{player_id}/vision", response_model=None)
def vision(
    match_id: int,
    player_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
    cell_m: float = Query(3.0, ge=2.0, le=10.0),
) -> dict[str, Any]:
    """Geometric visual access of a player from head geometry (visual_access_v1); not gaze or perception."""
    state, meta = _load(match_id, timestamp_ms, period, timebase)
    p = _player(state, meta, player_id)
    out = _envelope(
        state,
        "vision",
        player_id=player_id,
        model_version="visual_access_v1",
        params=VISION.__dict__,
        pose_source=meta["pose_source"],
        status="unavailable",
    )
    if p is None:
        return _not_tracked(out)
    head = head_estimate(p.get("joints"), FACING_POLICY, VISION)
    if head is None:
        out["reason"] = "pose_missing" if p.get("joints") is None else "head_unavailable"
        return out
    speed = math.hypot(*p["velocity"]) if p.get("velocity") else None
    others = [(q["x"], q["y"]) for pid, q in state["players"].items() if pid != player_id]
    targets = [
        (q["player_id"], q["side"], (q["x"], q["y"])) for q in state["players"].values() if q["player_id"] != player_id
    ]
    access = target_access((p["x"], p["y"]), head, [t[2] for t in targets], others, speed, VISION)
    for (pid, side, _), a in zip(targets, access):
        a["player_id"] = pid
        a["teammate"] = side == p["side"]
    grid, _ = pitch_grid(meta["pitch_length"], meta["pitch_width"], cell_m)
    vmap = vision_map((p["x"], p["y"]), head, grid, others, speed, VISION)
    out.update(
        status="available",
        head=head,
        speed_mps=speed,
        targets=access,
        grid={
            "x": sorted(set(np.round(grid[:, 0], 3).tolist())),
            "y": sorted(set(np.round(grid[:, 1], 3).tolist())),
            "p_visible": np.round(vmap, 3).tolist(),
        },
    )
    return out


@router.get("/matches/{match_id}/players/{player_id}/options", response_model=None)
def options(
    match_id: int,
    player_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
) -> dict[str, Any]:
    """Outcome-independent passing options of the player on the ball, with visual access (EXPERIMENTAL)."""
    state, meta = _load(match_id, timestamp_ms, period, timebase)
    p = _player(state, meta, player_id)
    out = _envelope(
        state,
        "options",
        player_id=player_id,
        model_versions={"options": "opportunities_v1", "interception": "interception_v1", "vision": "visual_access_v1"},
        status="unavailable",
    )
    if p is None:
        return _not_tracked(out)
    sign = attack_sign(p["attacking_side"])
    if sign is None:
        out["reason"] = "attack_direction_unknown"
        return out
    mates = [_state_of(q) for q in state["players"].values() if q["side"] == p["side"]]
    opponents = [_state_of(q) for q in state["players"].values() if q["side"] != p["side"]]
    opts = passing_options(_state_of(p), mates, opponents, sign, meta["pitch_length"], MOTION, BALL)
    head = head_estimate(p.get("joints"), FACING_POLICY, VISION)
    speed = math.hypot(*p["velocity"]) if p.get("velocity") else None
    others = [(q["x"], q["y"]) for pid, q in state["players"].items() if pid != player_id]
    access = target_access((p["x"], p["y"]), head, [o["target_xy"] for o in opts], others, speed, VISION)
    for o, a in zip(opts, access):
        o["p_visible"] = a["p_visible"]
    out.update(
        status="available",
        in_possession=state["possession_side"] == p["side"],
        options=opts,
        awareness=awareness_metrics(opts, access),
    )
    return out


@router.get("/matches/{match_id}/report", response_model=None)
def match_report_endpoint(match_id: int) -> dict[str, Any]:
    """Post-match analyst report (post_match_report_v1, docs/research.md claim policy); computed from the store."""
    require_configured_match(match_id)
    with connect() as con:
        return reports.match_report(con, match_id, SETTINGS, ROOT)


@router.get("/matches/{match_id}/episodes", response_model=None)
def episode_list(match_id: int) -> dict[str, Any]:
    """Engagement episodes with pose status and outcome (episode_list_v1, docs/user-guide.md)."""
    require_configured_match(match_id)
    path = database_path()
    return _episode_list(str(path), path.stat().st_mtime_ns if path.exists() else 0, match_id)


@lru_cache(maxsize=4)
def _episode_list(store_path: str, store_mtime_ns: int, match_id: int) -> dict[str, Any]:
    """Episode library of one match, computed once per store version (about 1 s each time otherwise)."""
    with connect() as con:
        return episodes.list_episodes(con, match_id)


@router.get("/matches/{match_id}/episodes/{episode_id}", response_model=None)
def episode_bundle(match_id: int, episode_id: str) -> dict[str, Any]:
    """One precomputed episode for Match Studio (episode_v1); cached per store and code version."""
    require_configured_match(match_id)
    with connect() as con:
        return episodes.build_episode(con, match_id, episode_id)


@router.get("/matches/{match_id}/episodes/{episode_id}/pose", response_model=None)
def episode_pose(match_id: int, episode_id: str, player_id: int = Query(...)) -> dict[str, Any]:
    """Measured skeletons of one player in the episode window (3D inspector)."""
    require_configured_match(match_id)
    with connect() as con:
        return episodes.episode_pose(con, match_id, episode_id, player_id)


@router.get("/insights", response_model=None)
def insight_cards() -> dict[str, Any]:
    """Curated findings (insights_v1, insight_rule_v2), recomputed only when the store or an experiment changes."""
    path = database_path()
    records = ROOT / "outputs" / "experiments"
    experiments: tuple[tuple[str, int], ...] = tuple(
        sorted((f.as_posix(), f.stat().st_mtime_ns) for f in records.rglob("*") if f.is_file())
    )
    return _insight_cards(str(path), path.stat().st_mtime_ns if path.exists() else 0, experiments)


@lru_cache(maxsize=2)
def _insight_cards(store_path: str, store_mtime_ns: int, experiments: tuple[tuple[str, int], ...]) -> dict[str, Any]:
    """Findings of one store and experiment state (about 1.5 s to compute)."""
    from pose2pitch.twin.twin_research import engagement_summary

    return {**insights.build_insights(connect), "engagement_study": engagement_summary()}


@router.get("/provenance", response_model=None)
def provenance() -> dict[str, Any]:
    """Metric/model versions, experiment records and data lineage for the dashboard."""
    experiments = []
    for folder in sorted((ROOT / "outputs" / "experiments").glob("exp_*")):
        for run_file in sorted(folder.rglob("run.json")):
            run = json.loads(run_file.read_text(encoding="utf-8"))
            metrics_file = run_file.with_name("metrics.json")
            metrics = json.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.exists() else {}
            experiments.append(
                {
                    "experiment_id": run.get("experiment_id"),
                    "path": run_file.parent.relative_to(ROOT).as_posix(),
                    "status": run.get("status"),
                    "git_commit": run.get("git_commit"),
                    "dirty_worktree": run.get("dirty_worktree"),
                    "not_evidence": bool(metrics.get("not_evidence")),
                    "superseded": (folder / "README.md").exists()
                    and "SUPERSEDED" in (folder / "README.md").read_text(encoding="utf-8"),
                }
            )
        if not list(folder.rglob("run.json")):
            experiments.append(
                {
                    "experiment_id": folder.name,
                    "path": folder.relative_to(ROOT).as_posix(),
                    "status": "pre-registered, not run",
                }
            )
    inventory = ROOT / "outputs" / "manifests" / "data_inventory.json"
    pose, derived = {}, []
    try:
        with connect() as con:
            pose = {str(m): _pose_source(con, m)["status"] for m in SETTINGS["matches"]}
            derived = [
                {
                    key: entry[key]
                    for key in (
                        "table_name",
                        "match_id",
                        "metric_version",
                        "schema_version",
                        "pipeline_version",
                        "source_revision",
                        "input_fingerprint",
                        "code_commit",
                        "code_dirty",
                        "row_count",
                        "generated_at_utc",
                    )
                }
                for entry in derived_store.catalog(con)
            ]
    except FileNotFoundError:
        pose = {str(m): "store_missing" for m in SETTINGS["matches"]}
    return {
        "schema_version": SCHEMA_VERSION,
        "versions": {
            "facing": "facing_v2",
            "drs": "drs_v0_3",
            "pose_quality": "pose_quality_v1",
            "pose_features": "pose_features_v1",
            "kinematics": "kinematics_v1",
            "reach_xy": "reach_xy_v1",
            "reach_pose": "reach_pose_v1",
            "interception": "interception_v1",
            "visual_access": "visual_access_v1",
            "opportunities": "opportunities_v1",
            "event_windows": "event_windows_v1",
            "source_contract": "source_contract_v1",
        },
        "upstream_revision": SETTINGS["downloads"]["github_revision"],
        "inventory_available": inventory.exists(),
        "pose_status": pose,
        "derived_tables": derived,
        "experiments": experiments,
    }
