"""Held-out engagement movement and directional-readiness evaluation."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from pose2pitch.research.evaluation import (
    auc,
    brier,
    calibration_table,
    expected_calibration_error,
    fit_logistic,
    log_loss,
)
from pose2pitch.research.evaluation import paired_block_bootstrap_diff

EXPERIMENT_ID = "exp_20261207_defensive_twin_v01"
RESEARCH_VERSION = "defensive_twin_engagement_v1"
EMPIRICAL_DRI_VERSION = "dri_empirical_v1"
PRIMARY_HORIZON_MS = 1000
HORIZONS_MS = (300, 500, PRIMARY_HORIZON_MS, 1500, 2000)
DIR_OFFSETS_DEG = tuple(range(0, 360, 45))

TRACKING = ("x_m", "y_m", "vx_mps", "vy_mps", "ax_mps2", "ay_mps2", "speed_mps", "carrier_distance_m")
TORSO = ("torso_cos", "torso_sin")
POSTURE = (
    "mean_knee_flexion_deg",
    "stance_width_m",
    "pelvis_height_m",
    "trunk_lean_deg",
    "shoulder_hip_separation_deg",
    "knee_flexion_asymmetry_deg",
)
HEAD = ("head_cos", "head_sin", "carrier_visual_access")
TEMPORAL = ("mean_knee_flexion_rate_deg_s", "stance_width_rate_mps")
ARMS = dict(
    M0=TRACKING,
    M1=TRACKING + TORSO,
    M2=TRACKING + POSTURE,
    M3=TRACKING + TORSO + POSTURE,
    M4=TRACKING + HEAD,
    M5=TRACKING + TORSO + POSTURE + HEAD,
)
CORE_FEATURES = ARMS["M5"]
DIRECTIONAL_TERMS = ("direction_cos", "direction_sin", "velocity_projected", "accel_projected")
DIRECTIONAL_POSE_TERMS = ("torso_projection", "torso_cross", "stance_projection", "knee_projection")


@dataclass(frozen=True)
class ResearchPolicy:
    """Fixed outcome, model and bootstrap settings for this experiment version."""

    l2: float = 10.0
    bootstrap_samples: int = 1000
    bootstrap_seed: int = 20261207
    block_ms: int = 30_000
    reach_coverage: float = 0.9
    direction_speed_mps: float = 1.0
    direction_excess_mps: float = 0.25
    turn_speed_mps: float = 2.0
    turn_min_displacement_m: float = 0.5
    turn_threshold_deg: float = 45.0
    acceleration_gain_mps: float = 0.75
    containment_distance_m: float = 3.0
    containment_progress_m: float = 1.0


def finite_number(value: object) -> float | None:
    """Read a finite numeric value without turning missing values into zeros."""
    return float(value) if isinstance(value, (int, float, np.number)) and np.isfinite(value) else None


def engagement_inputs(
    position: Sequence[float],
    velocity: Sequence[float],
    acceleration: Sequence[float],
    carrier_position: Sequence[float],
    features: Mapping[str, Any],
    *,
    torso_facing_deg: float | None,
    carrier_visual_access: float | None,
) -> tuple[dict[str, float | None], float] | None:
    """Transform current tracking and posture into the carrier-oriented research coordinate system."""
    xy = np.asarray(position, dtype=float)
    u = np.asarray(carrier_position, dtype=float) - xy
    v, a = np.asarray(velocity, dtype=float), np.asarray(acceleration, dtype=float)
    dist = float(np.linalg.norm(u))
    if not np.all(np.isfinite([xy, u, v, a])) or dist <= 1e-6:
        return None
    u /= dist
    r = np.array([u, [-u[1], u[0]]])
    bearing = math.degrees(math.atan2(u[1], u[0]))
    state = dict(zip(TRACKING, [*(r @ xy), *(r @ v), *(r @ a), float(np.linalg.norm(v)), dist]))
    result: dict[str, float | None] = {key: float(value) for key, value in state.items()}
    result.update({name: finite_number(features.get(name)) for name in POSTURE + TEMPORAL})
    for prefix, heading in (("torso", torso_facing_deg), ("head", finite_number(features.get("head_direction_deg")))):
        relative = math.radians(heading - bearing) if heading is not None else None
        result[f"{prefix}_cos"] = math.cos(relative) if relative is not None else None
        result[f"{prefix}_sin"] = math.sin(relative) if relative is not None else None
    result["carrier_visual_access"] = finite_number(carrier_visual_access)
    return result, bearing


def direction_inputs(inputs: Mapping[str, Any], offset_deg: float) -> dict[str, float | None]:
    """Add fixed-bearing projections for the empirical movement model."""
    angle = math.radians(offset_deg)
    c, s = math.cos(angle), math.sin(angle)
    result = {name: finite_number(value) for name, value in inputs.items()}
    result.update(direction_cos=c, direction_sin=s)
    for term, x_key, y_key in (
        ("velocity_projected", "vx_mps", "vy_mps"),
        ("accel_projected", "ax_mps2", "ay_mps2"),
        ("torso_projection", "torso_cos", "torso_sin"),
        ("torso_cross", "torso_sin", "torso_cos"),
    ):
        x, y = result.get(x_key), result.get(y_key)
        result[term] = c * x + (-s if term == "torso_cross" else s) * y if x is not None and y is not None else None
    for term, key in (("stance_projection", "stance_width_m"), ("knee_projection", "mean_knee_flexion_deg")):
        value, projection = result.get(key), result["torso_projection"]
        result[term] = value * projection if value is not None and projection is not None else None
    return result


def predict_empirical_dri(
    coefficients: Mapping[str, Any], inputs: Mapping[str, Any], offset_deg: float = 0.0
) -> float | None:
    """Estimate one fold's defined reactive-movement probability; return null when input data are absent."""
    if coefficients.get("metric_version") != EMPIRICAL_DRI_VERSION or not math.isfinite(offset_deg):
        return None
    values = direction_inputs(inputs, offset_deg)
    vector = np.array([values.get(name) for name in coefficients["features"]], dtype=float)
    if not np.all(np.isfinite(vector)):
        return None
    z = ((vector - coefficients["mean"]) / coefficients["scale"]) @ coefficients["coef"] + coefficients["intercept"]
    return float(1.0 / (1.0 + np.exp(-np.clip(z, -35, 35))))


def _matrix(rows: Sequence[dict], names: Sequence[str]) -> np.ndarray:
    """Build a fixed-order model matrix, retaining missing features as NaN."""
    return np.array([[row["features"].get(name) for name in names] for row in rows], dtype=float)


def _move_fit(x: np.ndarray, y: np.ndarray, test: np.ndarray, l2: float) -> tuple[np.ndarray, np.ndarray]:
    """Fit vector residuals with training-only standardization and an unpenalized intercept."""
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1.0
    design = np.column_stack((np.ones(len(x)), (x - mean) / scale))
    reg = np.eye(design.shape[1]) * l2
    reg[0, 0] = 0.0
    weights = np.linalg.solve(design.T @ design + reg, design.T @ y)
    test_design = np.column_stack((np.ones(len(test)), (test - mean) / scale))
    return design @ weights, test_design @ weights


def _average_precision(labels: np.ndarray, scores: np.ndarray) -> float:
    """Stepwise precision-recall area with tied probabilities handled as a single threshold."""
    if not labels.any():
        return math.nan
    order = np.argsort(-scores, kind="stable")
    idx = np.r_[np.flatnonzero(np.diff(scores[order])) + 1, len(order)]
    tp = np.cumsum(labels[order])[idx - 1]
    return float((np.diff(tp, prepend=0) * (tp / idx)).sum() / tp[-1])


def _binary_metrics(labels: np.ndarray, scores: np.ndarray, reliability: bool) -> dict:
    """Summarize binary discrimination, scoring and optional reliability bins."""
    result = {
        "n": len(labels),
        "positives": int(labels.sum()),
        "log_loss": log_loss(labels, scores),
        "brier": brier(labels, scores),
        "roc_auc": auc(labels, scores),
        "average_precision": _average_precision(labels, scores),
        "ece": expected_calibration_error(labels, scores),
    }
    if reliability:
        result["calibration"] = calibration_table(labels, scores)
    return result


def _blocks(rows: Sequence[dict], policy: ResearchPolicy) -> np.ndarray:
    """Name period-bounded temporal blocks for a single held-out match."""
    return np.array([f"{r['period']}:{r['timestamp_ms'] // policy.block_ms}" for r in rows])


def _paired(a: np.ndarray, b: np.ndarray, rows: Sequence[dict], policy: ResearchPolicy) -> dict:
    """Estimate a paired mean contrast and its temporal block-bootstrap interval."""
    mean, lo, hi = paired_block_bootstrap_diff(
        a, b, _blocks(rows, policy), policy.bootstrap_samples, policy.bootstrap_seed
    )
    return {"delta": mean, "ci95": [lo, hi]}


def _matrix_choices(names: Sequence[str], master: Sequence[str] = CORE_FEATURES) -> list[int]:
    """Resolve model feature names to the common design matrix columns."""
    return [master.index(name) for name in names]


def _position_targets(rows: Sequence[dict]) -> np.ndarray:
    """Collect observed displacements in the carrier-oriented basis."""
    return np.array([r["displacement"] for r in rows], dtype=float)


def _movement(
    train: list[dict],
    test: list[dict],
    horizon_ms: int,
    policy: ResearchPolicy,
    variants: Mapping[str, Sequence[str]] = ARMS,
    master: tuple[str, ...] = CORE_FEATURES,
) -> tuple[dict, dict[str, np.ndarray]]:
    """Train residual regressions and report comparable movement errors and reach coverage."""
    a, b = _matrix(train, master), _matrix(test, master)
    y_a, y_b = _position_targets(train), _position_targets(test)
    base_a = a[:, _matrix_choices(("vx_mps", "vy_mps"), master)] * (horizon_ms / 1000)
    base_b = b[:, _matrix_choices(("vx_mps", "vy_mps"), master)] * (horizon_ms / 1000)
    errors = {}
    result = {}
    for name, names in variants.items():
        idx = _matrix_choices(names, master)
        pred_a, pred_b = _move_fit(a[:, idx], y_a - base_a, b[:, idx], policy.l2)
        observed_b = pred_b + base_b
        train_error = np.linalg.norm(pred_a + base_a - y_a, axis=1)
        error = np.linalg.norm(observed_b - y_b, axis=1)
        radius = float(np.quantile(train_error, policy.reach_coverage, method="higher"))
        valid = (np.linalg.norm(observed_b, axis=1) > 1e-8) & (np.linalg.norm(y_b, axis=1) > 1e-8)
        signed = np.arctan2(observed_b[valid, 1], observed_b[valid, 0]) - np.arctan2(y_b[valid, 1], y_b[valid, 0])
        angular = np.abs(np.degrees(np.arctan2(np.sin(signed), np.cos(signed))))
        result[name] = {
            "mae_m": float(error.mean()),
            "rmse_m": float(np.sqrt(np.mean(error**2))),
            "median_error_m": float(np.median(error)),
            "p90_error_m": float(np.quantile(error, 0.9)),
            "direction_mae_deg": float(angular.mean()) if valid.any() else None,
            "n_direction": int(valid.sum()),
            "reach_region": {
                "radius_m": radius,
                "test_coverage": float(np.mean(error <= radius)),
                "target_train_coverage": policy.reach_coverage,
            },
        }
        errors[name] = error
    for name, error in errors.items():
        result[name]["vs_m0_mae_m"] = _paired(error, errors["M0"], test, policy)
        result[name]["vs_m0_relative_error"] = (
            float(error.mean() / errors["M0"].mean() - 1.0) if errors["M0"].mean() else None
        )
    if "M3" in errors and "M1" in errors:
        result["M3"]["vs_m1_mae_m"] = _paired(errors["M3"], errors["M1"], test, policy)
    return result, errors


def _labels(row: dict, policy: ResearchPolicy) -> dict[str, bool | None]:
    """Apply the protocol outcome definitions to one engagement endpoint."""
    f = row["features"]
    dx, dy = row["displacement"]
    angle = math.degrees(math.atan2(dy, dx) - math.atan2(f["vy_mps"], f["vx_mps"]))
    angle = abs((angle + 180) % 360 - 180)
    progress = row.get("carrier_goalward_progress_m")
    distance = row.get("end_separation_m")
    speed = row.get("end_speed_mps")
    return {
        "direction_change": angle > policy.turn_threshold_deg
        if f["speed_mps"] >= policy.turn_speed_mps and math.hypot(dx, dy) >= policy.turn_min_displacement_m
        else None,
        "reactive_acceleration": speed - f["speed_mps"] >= policy.acceleration_gain_mps if speed is not None else None,
        "containment": distance <= policy.containment_distance_m and progress <= policy.containment_progress_m
        if distance is not None and progress is not None
        else None,
        "possession_gain": row.get("defender_team_possession"),
        "pass_interception": row.get("pass_interception"),
    }


def _outcomes(train: list[dict], test: list[dict], policy: ResearchPolicy, reliability: bool) -> dict:
    """Fit the observed football outcomes separately on their valid cohorts."""
    a, b = _matrix(train, CORE_FEATURES), _matrix(test, CORE_FEATURES)
    ta, tb = [_labels(r, policy) for r in train], [_labels(r, policy) for r in test]
    results = {}
    for target in ta[0]:
        ya, yb = (np.array([labels[target] for labels in group], dtype=float) for group in (ta, tb))
        qa, qb = np.isfinite(ya), np.isfinite(yb)
        if len(set(ya[qa])) < 2 or not qb.any():
            results[target] = {
                "status": "unavailable",
                "n_train": int(qa.sum()),
                "n_test": int(qb.sum()),
                "reason": "insufficient_observed_outcome_classes",
            }
            continue
        results[target] = {"status": "evaluated", "n_train": int(qa.sum()), "n_test": int(qb.sum()), "models": {}}
        for arm, names in ARMS.items():
            idx = _matrix_choices(names)
            model = fit_logistic(a[qa][:, idx], ya[qa], l2=policy.l2)
            p = model.predict(b[qb][:, idx])
            results[target]["models"][arm] = _binary_metrics(yb[qb], p, reliability)
    return results


def _directional_fit(train: list[dict], test: list[dict], horizon: int, policy: ResearchPolicy) -> dict:
    """Fit directional response with eight predetermined candidate directions per engagement."""
    directions = np.radians(DIR_OFFSETS_DEG)
    basis = np.array([np.cos(directions), np.sin(directions)]).T

    def expand(rows: list[dict]) -> tuple[list[dict], np.ndarray]:
        """Expand engagements into fixed candidate directions and their observed labels."""
        states = [{"features": direction_inputs(r["features"], offset)} for r in rows for offset in DIR_OFFSETS_DEG]
        progress = _position_targets(rows) @ basis.T
        expect = _matrix(rows, ("vx_mps", "vy_mps")) @ basis.T * (horizon / 1000)
        step = progress >= policy.direction_speed_mps * (horizon / 1000)
        excess = progress - expect >= policy.direction_excess_mps * (horizon / 1000)
        return states, (step & excess).ravel().astype(float)

    sa, ya = expand(train)
    sb, yb = expand(test)
    if len(set(ya)) < 2:
        return {"status": "unavailable", "reason": "one_training_class"}
    result: dict[str, Any] = {
        "status": "evaluated",
        "horizon_ms": horizon,
        "direction_offsets_deg": list(DIR_OFFSETS_DEG),
        "n_train_episodes": len(train),
        "n_test_episodes": len(test),
        "models": {},
    }
    for arm, terms in (
        ("M0", TRACKING + DIRECTIONAL_TERMS),
        ("M3", ARMS["M3"] + DIRECTIONAL_TERMS + DIRECTIONAL_POSE_TERMS),
    ):
        model = fit_logistic(_matrix(sa, terms), ya, l2=policy.l2 * len(DIR_OFFSETS_DEG))
        predicted = model.predict(_matrix(sb, terms))
        scores = _binary_metrics(yb, predicted, horizon == PRIMARY_HORIZON_MS)
        row_errors = -(yb * np.log(predicted) + (1 - yb) * np.log1p(-predicted)).reshape(len(test), -1).mean(axis=1)
        if arm == "M0":
            baseline_errors = row_errors
        scores["vs_m0_log_loss"] = _paired(row_errors, baseline_errors, test, policy)
        scores["parameters"] = {
            "metric_version": EMPIRICAL_DRI_VERSION,
            "features": list(terms),
            "coef": model.coef.tolist(),
            "scale": model.scale.tolist(),
            "mean": model.mean.tolist(),
            "intercept": model.intercept,
        }
        result["models"][arm] = scores
    return result


def _strata(test: list[dict], errors: dict[str, np.ndarray]) -> dict:
    """Describe held-out displacement error across prespecified contextual strata."""
    groups: dict[str, list[int]] = {}
    for i, row in enumerate(test):
        speed = row["features"]["speed_mps"]
        for key in (
            f"phase:{row.get('phase') or 'unknown'}",
            f"speed:{'slow' if speed < 2 else 'fast' if speed >= 5 else 'medium'}",
        ):
            groups.setdefault(key, []).append(i)
    return {
        group: {
            "n": len(indices),
            "m0_mae_m": float(errors["M0"][indices].mean()),
            "m2_mae_m": float(errors["M2"][indices].mean()),
            "m3_worse_by_half_m": int((errors["M3"][indices] - errors["M0"][indices] >= 0.5).sum()),
        }
        for group, indices in sorted(groups.items())
    }


def _ablate(train: list[dict], test: list[dict], main_m3: np.ndarray, policy: ResearchPolicy) -> dict:
    """Refit the model without each posture term and compare paired errors."""
    leave_out = {name: tuple(n for n in ARMS["M3"] if n != name) for name in POSTURE}
    variants = {"M0": TRACKING, **leave_out}
    _, drops = _movement(train, test, PRIMARY_HORIZON_MS, policy, variants)
    feature_contribution = {name: _paired(drops[name], main_m3, test, policy) for name in leave_out}
    a = [r for r in train if all(r["features"].get(n) is not None for n in TEMPORAL)]
    b = [r for r in test if all(r["features"].get(n) is not None for n in TEMPORAL)]
    temporal: dict[str, Any] = {"n_train": len(a), "n_test": len(b), "status": "unavailable"}
    if a and b:
        arms = {"M0": TRACKING, "M3": ARMS["M3"], "M3+temporal": ARMS["M3"] + TEMPORAL}
        evaluation, errors = _movement(a, b, PRIMARY_HORIZON_MS, policy, arms, CORE_FEATURES + TEMPORAL)
        temporal.update(
            status="evaluated",
            models=evaluation,
            vs_static_m3_mae_m=_paired(errors["M3+temporal"], errors["M3"], b, policy),
        )
    return {"posture_leave_one_out_m": feature_contribution, "temporal": temporal}


def evaluate_engagements(
    rows: Sequence[dict], match_ids: Sequence[int], policy: ResearchPolicy = ResearchPolicy()
) -> dict:
    """Run the frozen engagement protocol with strict leave-one-match-out training."""
    if len(set(match_ids)) < 2:
        raise ValueError("Two distinct matches are required for held-out evaluation")
    complete = [r for r in rows if all(finite_number(r["features"].get(n)) is not None for n in CORE_FEATURES)]
    folds = []
    for match in match_ids:
        fold: dict[str, Any] = {
            "held_out_match": match,
            "train_matches": [m for m in match_ids if m != match],
            "horizons": {},
        }
        for horizon in HORIZONS_MS:
            eligible = [r for r in complete if r["horizon_ms"] == horizon]
            train = [r for r in eligible if r["match_id"] in fold["train_matches"]]
            test = [r for r in eligible if r["match_id"] == match]
            item: dict[str, Any] = {"n_train": len(train), "n_test": len(test), "status": "unavailable"}
            fold["horizons"][str(horizon)] = item
            if not train or not test:
                continue
            movement, err = _movement(train, test, horizon, policy)
            primary = horizon == PRIMARY_HORIZON_MS
            item.update(
                status="evaluated",
                movement=movement,
                outcomes=_outcomes(train, test, policy, primary),
                empirical_dri=_directional_fit(train, test, horizon, policy),
            )
            if primary:
                item["ablation"] = _ablate(train, test, err["M3"], policy)
                item["diagnostics"] = _strata(test, err)
        folds.append(fold)
    return {"protocol_version": RESEARCH_VERSION, "research_status": "exploratory", "folds": folds}
