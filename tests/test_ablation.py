"""Scientific tests: the ablation harness must find real signal and reject noise."""

import numpy as np
import pytest

from pose2pitch.research.ablation import (
    direction_change_dataset,
    evaluate_direction_change,
    evaluate_displacement,
    evaluate_tightness,
    missingness_summary,
)
from pose2pitch.space.reachability import MotionParams, PoseParams


def synthetic(informative: bool, n_per_match: int = 2500, seed: int = 0, horizons=(1000,)):
    """Synthetic anchors where facing does (`informative`) or does not drive turns, for the harness checks."""
    rng = np.random.default_rng(seed)
    rows = {
        k: []
        for k in (
            "match_id",
            "period",
            "player_id",
            "timestamp_ms",
            "x",
            "y",
            "vx",
            "vy",
            "vx_prev",
            "vy_prev",
            "horizon_ms",
            "x_h",
            "y_h",
            "torso_facing_deg",
            "head_torso_delta_deg",
            "shoulder_hip_delta_deg",
            "left_knee_flexion_deg",
            "right_knee_flexion_deg",
            "stance_width_m",
            "trunk_lean_deg",
            "facing_status",
            "pose_present",
            "in_possession",
        )
    }
    for match in (1, 2):
        for i in range(n_per_match):
            speed = rng.uniform(2.5, 7.0)
            heading = rng.uniform(-180, 180)
            offset = rng.uniform(-180, 180)  # facing relative to movement
            facing = heading + offset
            if informative:
                p_turn = 1 / (1 + np.exp(-(abs(offset) - 90) / 15))
            else:
                p_turn = 0.3
            turn = rng.random() < p_turn
            new_heading = facing if turn else heading
            if turn and abs(((new_heading - heading + 180) % 360) - 180) <= 45:
                new_heading = heading + 90  # keep the label definition consistent
            vx, vy = speed * np.cos(np.radians(heading)), speed * np.sin(np.radians(heading))
            for h in horizons:
                hs = h / 1000
                dist = speed * hs
                rows["match_id"].append(match)
                rows["period"].append(1)
                rows["player_id"].append(i % 40)
                rows["timestamp_ms"].append(i * 1000)
                rows["x"].append(0.0)
                rows["y"].append(0.0)
                rows["vx"].append(vx)
                rows["vy"].append(vy)
                rows["vx_prev"].append(vx + rng.normal(0, 0.3))
                rows["vy_prev"].append(vy + rng.normal(0, 0.3))
                rows["horizon_ms"].append(h)
                rows["x_h"].append(dist * np.cos(np.radians(new_heading)) + rng.normal(0, 0.1))
                rows["y_h"].append(dist * np.sin(np.radians(new_heading)) + rng.normal(0, 0.1))
                rows["torso_facing_deg"].append(facing % 360)
                rows["head_torso_delta_deg"].append(rng.normal(0, 20))
                rows["shoulder_hip_delta_deg"].append(rng.normal(0, 10))
                rows["left_knee_flexion_deg"].append(30.0)
                rows["right_knee_flexion_deg"].append(32.0)
                rows["stance_width_m"].append(0.4)
                rows["trunk_lean_deg"].append(8.0)
                rows["facing_status"].append("resolved")
                rows["pose_present"].append(True)
                rows["in_possession"].append(bool(i % 2))
    data = {k: np.array(v, dtype=object if k in ("facing_status", "in_possession") else None) for k, v in rows.items()}
    blocks = np.array([f"{m}:{p}" for m, p in zip(data["match_id"], data["player_id"])], dtype=object)
    return data, blocks


def test_direction_change_label_uses_only_future_displacement():
    data, _ = synthetic(True, n_per_match=50)
    ds = direction_change_dataset(data)
    assert ds["n_complete"] == ds["n_eligible"] == 100
    changed = data.copy()
    changed["torso_facing_deg"] = np.zeros(100)
    assert np.array_equal(direction_change_dataset(changed)["label"], ds["label"])


def test_harness_detects_true_pose_signal():
    data, blocks = synthetic(True)
    result = evaluate_direction_change(data, data["match_id"], blocks, arms=("xy", "torso"), n_boot=200)
    for fold in result["folds"]:
        diff, lo, hi = fold["arms"]["torso"]["log_loss_minus_xy"]
        assert hi < 0, fold  # S1-style criterion satisfied
        assert fold["arms"]["torso"]["auc"] > fold["arms"]["xy"]["auc"] + 0.1


def test_harness_does_not_manufacture_signal_from_noise():
    data, blocks = synthetic(False, seed=4)
    result = evaluate_direction_change(data, data["match_id"], blocks, arms=("xy", "torso"), n_boot=200)
    for fold in result["folds"]:
        diff, lo, hi = fold["arms"]["torso"]["log_loss_minus_xy"]
        assert hi > 0, fold  # no CI below zero: no false claim
        assert abs(fold["arms"]["torso"]["auc"] - 0.5) < 0.08


def test_displacement_residual_uses_pose_when_informative():
    data, blocks = synthetic(True, n_per_match=1500, horizons=(1000, 2000))
    result = evaluate_displacement(data, data["match_id"], blocks, horizons=(1000, 2000), n_boot=100)
    for fold in result["folds"]:
        for h, entry in fold["by_horizon"].items():
            assert entry["pose_minus_xy_residual_mean"][2] < 0, (h, entry)


def test_insufficient_data_is_reported_not_scored():
    data, blocks = synthetic(True, n_per_match=5)
    result = evaluate_direction_change(data, data["match_id"], blocks, arms=("xy", "torso"), n_boot=10)
    assert all(f["status"] == "insufficient_data" for f in result["folds"])


def test_tightness_reaches_target_coverage_on_training_data():
    rng = np.random.default_rng(2)
    data, blocks = synthetic(False, n_per_match=300)
    # physically plausible world: players keep ~80 % of their velocity plus noise
    data["x_h"] = data["vx"] * 0.8 + rng.normal(0, 0.4, len(data["vx"]))
    data["y_h"] = data["vy"] * 0.8 + rng.normal(0, 0.4, len(data["vy"]))
    motion = MotionParams(0.2, 7.0, 8.0)
    result = evaluate_tightness(
        data, data["match_id"], blocks, motion, [PoseParams()], horizons=(1000,), area_sample=20, in_sample=True
    )
    entry = result["folds"][0]["by_horizon"]["1000"]
    assert entry["xy_coverage"] >= 0.95 - 1e-9 and entry["pose_coverage"] >= 0.95 - 1e-9
    assert not entry["xy_calibration_saturated"] and not entry["pose_calibration_saturated"]
    assert entry["xy_mean_area_m2"] > 0 and entry["pose_mean_area_m2"] > 0


def test_unreachable_coverage_is_flagged_as_saturated():
    data, blocks = synthetic(True, n_per_match=200)  # instantaneous reversals at full speed
    result = evaluate_tightness(
        data,
        data["match_id"],
        blocks,
        MotionParams(0.2, 7.0, 8.0),
        [PoseParams()],
        horizons=(1000,),
        area_sample=10,
        in_sample=True,
    )
    entry = result["folds"][0]["by_horizon"]["1000"]
    assert entry["xy_calibration_saturated"] and entry["xy_coverage"] < 0.95


def test_missingness_summary():
    data, _ = synthetic(True, n_per_match=20)
    data["facing_status"] = np.array(["resolved" if i % 4 else "ambiguous" for i in range(40)], dtype=object)
    summary = missingness_summary(data)
    assert summary["facing_resolved"]["n"] == 30 and summary["no_resolved_facing"]["n"] == 10
    assert 0 <= summary["all"]["share_in_possession"] <= 1
    assert sum(summary["all"]["share_by_pitch_third_x"]) == pytest.approx(1.0)
