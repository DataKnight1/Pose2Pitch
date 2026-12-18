"""Load recorded research and apply its held-out model within the engagement cohort."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from pose2pitch.config import ROOT
from pose2pitch.twin.defensive_research import EXPERIMENT_ID, engagement_inputs, predict_empirical_dri
from pose2pitch.body.orientation import resolve_facing

SPATIAL_EXPERIMENT_ID = "exp_20261207_pad_pc_reachability_v01"
_TORSO = ("lShoulder", "rShoulder", "lHip", "rHip")


@lru_cache(maxsize=2)
def _read_record(experiment_id: str, metrics_stamp: int, run_stamp: int) -> dict[str, Any]:
    """Read and validate the clean run and metrics for the given file revisions."""
    folder = ROOT / "outputs" / "experiments" / experiment_id
    try:
        run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "unavailable", "reason": "research_record_unreadable"}
    if run.get("status") != "completed" or run.get("dirty_worktree") is not False or metrics.get("not_evidence"):
        return {"status": "unavailable", "reason": "clean_full_data_run_required"}
    return {"status": "available", "experiment_id": experiment_id, "git_commit": run["git_commit"], "metrics": metrics}


def recorded_research(experiment_id: str = EXPERIMENT_ID) -> dict[str, Any]:
    """Return full-data experimental results only when their clean run is available."""
    folder = ROOT / "outputs" / "experiments" / experiment_id
    try:
        metrics_stamp, run_stamp = ((folder / name).stat().st_mtime_ns for name in ("metrics.json", "run.json"))
    except FileNotFoundError:
        return {"status": "unavailable", "reason": "research_record_missing"}
    return _read_record(experiment_id, metrics_stamp, run_stamp)


def engagement_summary() -> dict[str, Any] | None:
    """Extract the prespecified one-second contrast for the Discover view."""
    record = recorded_research()
    if record["status"] != "available":
        return None
    folds = []
    for fold in record["metrics"]["folds"]:
        result = fold["horizons"]["1000"]
        if result["status"] != "evaluated":
            continue
        comparison = result["movement"]["M2"]["vs_m0_mae_m"]
        folds.append(
            {
                "match_id": fold["held_out_match"],
                "n": result["n_test"],
                "delta_m": comparison["delta"],
                "ci95_m": comparison["ci95"],
            }
        )
    return {
        "experiment_id": EXPERIMENT_ID,
        "status": "exploratory",
        "folds": folds,
        "consistent_improvement": len(folds) == 2
        and all(fold["ci95_m"][1] is not None and fold["ci95_m"][1] < 0 for fold in folds),
    }


def empirical_readiness(
    frame: dict[str, Any],
    player: dict[str, Any],
    profile: dict[str, Any],
    joints: dict[str, Any] | None,
    bearing_deg: float | None,
) -> dict[str, Any]:
    """Apply the trained directional model at an eligible on-ball engagement anchor."""
    engagement = frame["tactical"]["engagement"]
    if not engagement or engagement["timestamp_ms"] != frame["timestamp_ms"]:
        return {"status": "unavailable", "reason": "on_ball_engagement_anchor_required"}
    carrier = next((a for a in frame["actors"] if a["player_id"] == engagement["carrier_id"]), None)
    if (
        not carrier
        or carrier["team_id"] == player["team_id"]
        or not carrier["detected"]
        or not player["velocity_window_detected"]
        or player["research_acceleration"] is None
        or not joints
    ):
        return {"status": "unavailable", "reason": "detected_carrier_tracking_and_pose_required"}
    record = recorded_research()
    if record["status"] != "available":
        return {"status": "unavailable", "reason": record["reason"]}
    held_out = frame["match"]["match_id"]
    fold = next((item for item in record["metrics"]["folds"] if item["held_out_match"] == held_out), None)
    experiment = (fold or {}).get("horizons", {}).get(str(frame["horizon_ms"]), {})
    models = experiment.get("empirical_dri", {}).get("models", {})
    trained = models.get("M3", {}).get("parameters")
    if not trained:
        return {"status": "unavailable", "reason": "comparable_model_missing"}
    torso = resolve_facing({name: joints[name] for name in _TORSO if name in joints})
    prepared = engagement_inputs(
        player["xy"],
        player["velocity"],
        player["research_acceleration"],
        carrier["xy"],
        profile["features"],
        torso_facing_deg=torso["facing_deg"],
        carrier_visual_access=None,
    )
    if prepared is None:
        return {"status": "unavailable", "reason": "incomplete_model_inputs"}
    inputs, carrier_bearing = prepared
    offset = 0.0 if bearing_deg is None else bearing_deg - carrier_bearing
    score = predict_empirical_dri(trained, inputs, offset)
    if score is None:
        return {"status": "unavailable", "reason": "incomplete_model_inputs"}
    return {
        "status": "available",
        "metric_version": trained["metric_version"],
        "lineage": "EXPERIMENTAL",
        "probability": score,
        "held_out_match": held_out,
        "experiment_id": EXPERIMENT_ID,
        "horizon_ms": frame["horizon_ms"],
        "offset_from_carrier_deg": offset,
        "outcome": "observed_projected_step_above_displacement_and_constant_velocity_thresholds",
    }
