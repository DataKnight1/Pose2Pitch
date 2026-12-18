"""Pose-vs-XY ablation analyses for exp_20261010_pose_reachability_ablation_v01 (ablation_v1).

Pure functions over the anchor dictionary produced by `pose2pitch.research.anchors` so the harness
can be tested on synthetic data with a known answer. Every fitted quantity is fitted
on the training rows of a fold only.
"""

from __future__ import annotations

import math
import warnings
from typing import Any, Hashable, Iterable, Sequence

import numpy as np

from pose2pitch.research.evaluation import (
    auc,
    brier,
    calibrate_scale,
    calibration_table,
    expected_calibration_error,
    fit_logistic,
    group_splits,
    log_loss,
    paired_block_bootstrap_diff,
)
from pose2pitch.space.reachability import (
    MotionParams,
    PoseParams,
    arrival_time_xy_pairs,
    reachable_disks,
    turn_penalty_s,
)

ABLATION_VERSION = "ablation_v1"
SCALE_CAP = 3.0
ARMS = ("xy", "torso", "head", "full")
DIRECTION_CHANGE_DEG = 45.0
MIN_SPEED_MPS = 2.0
MIN_DISPLACEMENT_M = 0.5


def _f(values: Iterable[float | None]) -> np.ndarray:
    """Float array with `None` as NaN (missing stays missing)."""
    return np.array([np.nan if v is None else float(v) for v in values], dtype=float)


def _wrap(deg: np.ndarray) -> np.ndarray:
    """Wrap angles in degrees to [-180, 180)."""
    return (deg + 180.0) % 360.0 - 180.0


def derived(data: dict[str, np.ndarray], accel_lag_s: float = 0.5) -> dict[str, np.ndarray]:
    """Derived anchor features: causal acceleration, facing-to-velocity offsets, head-to-torso angle, posture.

    Pose features are NaN where pose is missing or unresolved.
    """
    vx, vy = data["vx"].astype(float), data["vy"].astype(float)
    ax = (vx - _f(data["vx_prev"])) / accel_lag_s
    ay = (vy - _f(data["vy_prev"])) / accel_lag_s
    velocity_deg = np.degrees(np.arctan2(vy, vx))
    accel_angle = np.radians(_wrap(np.degrees(np.arctan2(ay, ax)) - velocity_deg))
    facing = _f(data.get("torso_facing_deg", [None] * len(vx)))
    fv = np.radians(_wrap(facing - velocity_deg))
    head = np.radians(_f(data.get("head_torso_delta_deg", [None] * len(vx))))
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN knee pairs stay NaN (missing)
        knees = (
            np.nanmean(
                np.vstack(
                    [
                        _f(data.get("left_knee_flexion_deg", [None] * len(vx))),
                        _f(data.get("right_knee_flexion_deg", [None] * len(vx))),
                    ]
                ),
                axis=0,
            )
            if len(vx)
            else np.array([])
        )
    return {
        "speed": np.hypot(vx, vy),
        "accel": np.hypot(ax, ay),
        "ax": ax,
        "ay": ay,
        "sin_acc": np.sin(accel_angle),
        "cos_acc": np.cos(accel_angle),
        "facing": facing,
        "sin_fv": np.sin(fv),
        "cos_fv": np.cos(fv),
        "abs_fv": np.abs(np.degrees(fv)) / 180.0,
        "sin_head": np.sin(head),
        "cos_head": np.cos(head),
        "twist": _f(data.get("shoulder_hip_delta_deg", [None] * len(vx))) / 90.0,
        "knee": knees / 90.0,
        "stance": _f(data.get("stance_width_m", [None] * len(vx))),
        "lean": _f(data.get("trunk_lean_deg", [None] * len(vx))) / 30.0,
    }


ARM_FEATURES = {
    "xy": ("speed", "accel", "sin_acc", "cos_acc"),
    "torso": ("speed", "accel", "sin_acc", "cos_acc", "sin_fv", "cos_fv", "abs_fv"),
    "head": ("speed", "accel", "sin_acc", "cos_acc", "sin_fv", "cos_fv", "abs_fv", "sin_head", "cos_head"),
    "full": (
        "speed",
        "accel",
        "sin_acc",
        "cos_acc",
        "sin_fv",
        "cos_fv",
        "abs_fv",
        "sin_head",
        "cos_head",
        "twist",
        "knee",
        "stance",
        "lean",
    ),
}


def direction_change_dataset(data: dict[str, np.ndarray], horizon_ms: int = 1000, arms: Sequence[str] = ARMS) -> dict:
    """Rows for analysis A: label = turn > 45 degrees over the next horizon (future only in the label)."""
    d = derived(data)
    disp_x, disp_y = data["x_h"] - data["x"], data["y_h"] - data["y"]
    disp = np.hypot(disp_x, disp_y)
    turn = np.abs(_wrap(np.degrees(np.arctan2(disp_y, disp_x)) - np.degrees(np.arctan2(data["vy"], data["vx"]))))
    eligible = (data["horizon_ms"] == horizon_ms) & (d["speed"] >= MIN_SPEED_MPS) & (disp >= MIN_DISPLACEMENT_M)
    needed = sorted({name for arm in arms for name in ARM_FEATURES[arm]})
    complete = eligible & np.all(np.isfinite(np.column_stack([d[n] for n in needed])), axis=1)
    return {
        "mask": complete,
        "label": (turn > DIRECTION_CHANGE_DEG).astype(float),
        "features": d,
        "n_eligible": int(eligible.sum()),
        "n_complete": int(complete.sum()),
    }


def evaluate_direction_change(
    data: dict[str, np.ndarray],
    groups: Sequence[Hashable],
    blocks: Sequence[Hashable],
    arms: Sequence[str] = ARMS,
    l2: float = 1.0,
    n_boot: int = 1000,
    seed: int = 20261010,
    in_sample: bool = False,
) -> dict:
    """Analysis A (primary, S1): does torso facing predict a >45° turn within 1 s beyond XY?

    Leave-one-group-out logistic regression per arm on complete-case anchors, with paired
    log-loss differences and block-bootstrap confidence intervals.
    """
    ds = direction_change_dataset(data, arms=arms)
    mask, y, feats = ds["mask"], ds["label"], ds["features"]
    groups, blocks = np.asarray(groups, dtype=object), np.asarray(blocks, dtype=object)
    folds = (
        [("in_sample", mask, mask)] if in_sample else [(g, tr & mask, te & mask) for g, tr, te in group_splits(groups)]
    )
    out = {"n_eligible": ds["n_eligible"], "n_complete": ds["n_complete"], "folds": []}
    for held_out, train, test in folds:
        if train.sum() < 20 or test.sum() < 20 or len(set(y[train])) < 2:
            out["folds"].append(
                {
                    "held_out": str(held_out),
                    "status": "insufficient_data",
                    "n_train": int(train.sum()),
                    "n_test": int(test.sum()),
                }
            )
            continue
        losses, fold = (
            {},
            {
                "held_out": str(held_out),
                "n_train": int(train.sum()),
                "n_test": int(test.sum()),
                "positive_rate_test": float(y[test].mean()),
                "arms": {},
            },
        )
        for arm in arms:
            cols = ARM_FEATURES[arm]
            model = fit_logistic(np.column_stack([feats[c][train] for c in cols]), y[train], l2=l2)
            p = model.predict(np.column_stack([feats[c][test] for c in cols]))
            eps = 1e-12
            losses[arm] = -(y[test] * np.log(np.clip(p, eps, 1)) + (1 - y[test]) * np.log(np.clip(1 - p, eps, 1)))
            fold["arms"][arm] = {
                "log_loss": log_loss(y[test], p),
                "brier": brier(y[test], p),
                "auc": auc(y[test], p),
                # descriptive reporting (added before the evidence run; criteria unchanged)
                "ece": expected_calibration_error(y[test], p),
                "calibration": calibration_table(y[test], p),
            }
        for arm in arms:
            if arm != "xy":
                fold["arms"][arm]["log_loss_minus_xy"] = paired_block_bootstrap_diff(
                    losses[arm], losses["xy"], blocks[test], n_boot, seed
                )
        out["folds"].append(fold)
    return out


def fit_beta(
    data: dict[str, np.ndarray], mask: np.ndarray, grid: Sequence[float] = tuple(np.arange(0.05, 3.001, 0.05))
) -> float:
    """Damping coefficient of the damped constant-velocity model that minimizes mean error on the masked rows."""
    h = data["horizon_ms"][mask] / 1000.0
    best, best_err = None, math.inf
    for beta in grid:
        drift = (1 - np.exp(-beta * h)) / beta
        err = np.hypot(
            data["x_h"][mask] - (data["x"][mask] + data["vx"][mask] * drift),
            data["y_h"][mask] - (data["y"][mask] + data["vy"][mask] * drift),
        ).mean()
        if err < best_err:
            best, best_err = float(beta), err
    return best


DISPLACEMENT_MIN_SPEED_MPS = 1.0


def evaluate_displacement(
    data: dict[str, np.ndarray],
    groups: Sequence[Hashable],
    blocks: Sequence[Hashable],
    horizons: Sequence[int] = (500, 1000, 1500, 2000),
    n_boot: int = 1000,
    seed: int = 20261010,
    in_sample: bool = False,
    min_speed_mps: float = DISPLACEMENT_MIN_SPEED_MPS,
) -> dict:
    """Analysis B: residual models on top of the damped predictor, in the velocity frame.

    Residuals are expressed along / across the current velocity (heading is undefined
    below `min_speed_mps`, so those anchors are excluded). Terms scale with speed x h,
    so the model is rotation invariant and comparable across players.
    """
    d = derived(data)
    groups, blocks = np.asarray(groups, dtype=object), np.asarray(blocks, dtype=object)
    usable = (
        np.isfinite(d["ax"]) & np.isfinite(d["facing"]) & np.isfinite(d["sin_head"]) & (d["speed"] >= min_speed_mps)
    )
    folds = (
        [("in_sample", usable, usable)]
        if in_sample
        else [(g, tr & usable, te & usable) for g, tr, te in group_splits(groups)]
    )
    out = {"n_usable": int(usable.sum()), "min_speed_mps": min_speed_mps, "folds": []}
    speed = np.maximum(d["speed"], 1e-9)
    ux, uy = data["vx"] / speed, data["vy"] / speed
    a_along, a_across = d["ax"] * ux + d["ay"] * uy, -d["ax"] * uy + d["ay"] * ux
    fv = np.arctan2(d["sin_fv"], d["cos_fv"])
    hv = fv + np.arctan2(d["sin_head"], d["cos_head"])
    for held_out, train, test in folds:
        if train.sum() < 20 or test.sum() < 20:
            out["folds"].append({"held_out": str(held_out), "status": "insufficient_data"})
            continue
        beta = fit_beta(data, train)
        fold = {"held_out": str(held_out), "beta": beta, "by_horizon": {}}
        for h in horizons:
            tr, te = train & (data["horizon_ms"] == h), test & (data["horizon_ms"] == h)
            if tr.sum() < 20 or te.sum() < 20:
                continue
            hs = h / 1000.0
            drift = (1 - np.exp(-beta * hs)) / beta

            def residual(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
                """Damped-predictor residuals of the masked anchors, along and across the current velocity."""
                rx = data["x_h"][mask] - (data["x"][mask] + data["vx"][mask] * drift)
                ry = data["y_h"][mask] - (data["y"][mask] + data["vy"][mask] * drift)
                return rx * ux[mask] + ry * uy[mask], -rx * uy[mask] + ry * ux[mask]

            def design(mask: np.ndarray, pose: bool) -> np.ndarray:
                """Residual-model design matrix: speed and acceleration terms, plus facing and head terms if `pose`."""
                sh = speed[mask] * hs
                cols = [np.ones(mask.sum()), sh, a_along[mask] * hs * hs, a_across[mask] * hs * hs]
                if pose:
                    cols += [
                        np.cos(fv[mask]) * sh,
                        np.sin(fv[mask]) * sh,
                        np.abs(fv[mask]) * sh,
                        np.cos(hv[mask]) * sh,
                        np.sin(hv[mask]) * sh,
                    ]
                return np.column_stack(cols)

            ra_tr, rc_tr = residual(tr)
            ra_te, rc_te = residual(te)
            errors = {"damped": np.hypot(ra_te, rc_te)}
            for name, pose in (("xy_residual", False), ("pose_residual", True)):
                a_tr, a_te = design(tr, pose), design(te, pose)
                ca = np.linalg.lstsq(a_tr, ra_tr, rcond=None)[0]
                cc = np.linalg.lstsq(a_tr, rc_tr, rcond=None)[0]
                errors[name] = np.hypot(ra_te - a_te @ ca, rc_te - a_te @ cc)
            b = blocks[te]
            fold["by_horizon"][str(h)] = {
                "n_test": int(te.sum()),
                **{f"{k}_mean_error_m": float(v.mean()) for k, v in errors.items()},
                "pose_minus_xy_residual_mean": paired_block_bootstrap_diff(
                    errors["pose_residual"], errors["xy_residual"], b, n_boot, seed
                ),
            }
        out["folds"].append(fold)
    return out


def evaluate_tightness(
    data: dict[str, np.ndarray],
    groups: Sequence[Hashable],
    blocks: Sequence[Hashable],
    motion: MotionParams,
    pose_grid: Sequence[PoseParams],
    horizons: Sequence[int] = (500, 1000, 1500, 2000),
    target: float = 0.95,
    area_cell_m: float = 0.5,
    area_sample: int = 2000,
    seed: int = 20261010,
    in_sample: bool = False,
    selection_sample: int = 200,
) -> dict:
    """Analysis C: matched-coverage reachable area, XY disk vs additive_turn."""
    rng = np.random.default_rng(seed)
    d = derived(data)
    usable = np.isfinite(d["facing"])
    groups = np.asarray(groups, dtype=object)
    folds = (
        [("in_sample", usable, usable)]
        if in_sample
        else [(g, tr & usable, te & usable) for g, tr, te in group_splits(groups)]
    )
    tau = motion.reaction_s

    def pose_times(mask: np.ndarray, params: MotionParams, pose: PoseParams) -> np.ndarray:
        """Arrival times at the observed future positions under the pose model (XY time plus turn penalty)."""
        ox, oy = data["x"][mask] + data["vx"][mask] * tau, data["y"][mask] + data["vy"][mask] * tau
        t = arrival_time_xy_pairs(
            data["x"][mask],
            data["y"][mask],
            data["vx"][mask],
            data["vy"][mask],
            data["x_h"][mask],
            data["y_h"][mask],
            params,
        )
        return t + turn_penalty_s(d["facing"][mask], ox, oy, data["x_h"][mask], data["y_h"][mask], pose)

    def disk_inside(mask: np.ndarray, params: MotionParams, h: float) -> tuple[np.ndarray, np.ndarray]:
        """Whether each observed future position lies in the scaled XY disk, and the disk areas."""
        cx, cy, r = reachable_disks(
            data["x"][mask], data["y"][mask], data["vx"][mask], data["vy"][mask], np.full(mask.sum(), h), params
        )
        return np.hypot(data["x_h"][mask] - cx, data["y_h"][mask] - cy) <= r, np.pi * r * r

    def pose_area(index: Iterable[int], params: MotionParams, pose: PoseParams, h: float) -> np.ndarray:
        """Grid-counted area of the pose-conditioned reachable region for each anchor."""
        areas = []
        for i in index:
            cx, cy, r = reachable_disks([data["x"][i]], [data["y"][i]], [data["vx"][i]], [data["vy"][i]], [h], params)
            r = float(r[0])
            if r <= 0:
                areas.append(0.0)
                continue
            g = np.arange(-r, r + area_cell_m, area_cell_m)
            gx, gy = np.meshgrid(cx[0] + g, cy[0] + g)
            tx, ty = gx.ravel(), gy.ravel()
            n = len(tx)
            t = arrival_time_xy_pairs(
                np.full(n, data["x"][i]),
                np.full(n, data["y"][i]),
                np.full(n, data["vx"][i]),
                np.full(n, data["vy"][i]),
                tx,
                ty,
                params,
                max_time_s=h + 0.5,
            )
            t = t + turn_penalty_s(
                np.full(n, d["facing"][i]),
                data["x"][i] + data["vx"][i] * tau,
                data["y"][i] + data["vy"][i] * tau,
                tx,
                ty,
                pose,
            )
            areas.append(float((t <= h).sum() * area_cell_m**2))
        return np.array(areas)

    out = {"n_usable": int(usable.sum()), "folds": []}
    for held_out, train, test in folds:
        fold = {"held_out": str(held_out), "by_horizon": {}}
        for h_ms in horizons:
            h = h_ms / 1000.0
            tr, te = train & (data["horizon_ms"] == h_ms), test & (data["horizon_ms"] == h_ms)
            if tr.sum() < 20 or te.sum() < 20:
                continue
            k_xy = calibrate_scale(lambda k: disk_inside(tr, motion.scaled(k), h)[0], target, hi=SCALE_CAP)
            inside_xy, area_xy = disk_inside(te, motion.scaled(k_xy), h)
            best = None
            sample_tr = rng.choice(np.flatnonzero(tr), size=min(area_sample, int(tr.sum())), replace=False)
            for pose in pose_grid:
                k = calibrate_scale(lambda kk: pose_times(tr, motion.scaled(kk), pose) <= h, target, hi=SCALE_CAP)
                area = pose_area(sample_tr[: max(1, selection_sample)], motion.scaled(k), pose, h).mean()
                if best is None or area < best[2]:
                    best = (pose, k, area)
            pose, k_pose, _ = best
            inside_pose = pose_times(te, motion.scaled(k_pose), pose) <= h
            sample_te = rng.choice(np.flatnonzero(te), size=min(area_sample, int(te.sum())), replace=False)
            fold["by_horizon"][str(h_ms)] = {
                "n_test": int(te.sum()),
                "xy_scale": k_xy,
                "xy_coverage": float(inside_xy.mean()),
                "xy_mean_area_m2": float(area_xy.mean()),
                "pose_params": vars(pose) if hasattr(pose, "__dict__") else str(pose),
                "pose_scale": k_pose,
                "pose_coverage": float(inside_pose.mean()),
                "pose_mean_area_m2": float(pose_area(sample_te, motion.scaled(k_pose), pose, h).mean()),
                "area_sample": int(len(sample_te)),
                # A scale at the cap means the target coverage was unreachable: not calibrated.
                "xy_calibration_saturated": bool(k_xy >= SCALE_CAP),
                "pose_calibration_saturated": bool(k_pose >= SCALE_CAP),
            }
        out["folds"].append(fold)
    return out


def missingness_summary(
    data: dict[str, np.ndarray], horizon_ms: int = 1000, beta: float = 0.15, pitch_length_m: float = 105.0
) -> dict:
    """Analysis D / EXP-009: anchors with vs without resolved facing."""
    at = data["horizon_ms"] == horizon_ms
    resolved = np.array([s == "resolved" for s in data.get("facing_status", [None] * len(at))], dtype=bool)
    present = np.asarray(data.get("pose_present", np.zeros(len(at), bool)), dtype=bool)
    h = horizon_ms / 1000.0
    drift = (1 - np.exp(-beta * h)) / beta
    err = np.hypot(data["x_h"] - (data["x"] + data["vx"] * drift), data["y_h"] - (data["y"] + data["vy"] * drift))
    speed = np.hypot(data["vx"], data["vy"])
    third = np.digitize(np.asarray(data["x"], float), [-pitch_length_m / 6, pitch_length_m / 6])

    def describe(mask: np.ndarray) -> dict[str, Any]:
        """Descriptive comparison of one anchor subset: error, speed, possession share and pitch thirds."""
        if not mask.any():
            return {"n": 0}
        poss = data["in_possession"][mask]
        return {
            "n": int(mask.sum()),
            "median_damped_error_m": float(np.median(err[mask])),
            "median_speed_mps": float(np.median(speed[mask])),
            "share_in_possession": float(np.mean([p is True for p in poss])),
            "share_by_pitch_third_x": [float(np.mean(third[mask] == k)) for k in range(3)],
        }

    return {
        "horizon_ms": horizon_ms,
        "pose_present": describe(at & present),
        "facing_resolved": describe(at & resolved),
        "no_resolved_facing": describe(at & ~resolved),
        "all": describe(at),
    }
