"""exp_20261010_reachability_xy_baseline_v02 — see the experiment README (pre-registered).

v02 supersedes v01: v01 read NULL previous velocities as 0 (NumPy masked-array
conversion), inflating the fitted a_max. v02 loads anchors through the NULL-safe
`pose2pitch.research.anchors.load_anchors` (identical anchor definition and row count).

    python scripts/research/run_reachability_xy_baseline.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402
from numpy.typing import ArrayLike  # noqa: E402

from pose2pitch.config import SETTINGS
from pose2pitch.research.evaluation import (
    block_bootstrap_ci,
    calibrate_scale,
    group_splits,
    paired_block_bootstrap_diff,
    summarize_errors,
)
from pose2pitch.research.experiment import ExperimentRun
from pose2pitch.research.anchors import load_anchors
from pose2pitch.space.reachability import MotionParams, reachable_disks

EXPERIMENT_ID = "exp_20261010_reachability_xy_baseline_v02"
PARAMS = {
    "anchor_grid_ms": 1000,
    "horizons_ms": [500, 1000, 1500, 2000],
    "velocity_window_samples": 5,
    "accel_lag_ms": 500,
    "require_detected": True,
    "beta_grid": [round(b, 2) for b in np.arange(0.05, 3.001, 0.05)],
    "reaction_s": 0.2,
    "capacity_quantile": 0.995,
    "coverage_target": 0.95,
    "coverage_horizon_ms": 1000,
    "bootstrap": {"n": 1000, "seed": 20261010, "blocks": "match,period,player"},
    "split": "leave_one_match_out",
    "speed_bands_mps": [0, 2, 5, 99],
}


def load(con: duckdb.DuckDBPyConnection) -> dict[str, np.ndarray]:
    """Movement anchors of the configured matches at the pre-registered horizons and grid."""
    return load_anchors(con, SETTINGS["matches"], PARAMS["horizons_ms"], PARAMS["anchor_grid_ms"])


def predict(data: dict[str, np.ndarray], model: str, beta: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Predicted positions at the horizon: static (M0), constant velocity (M1) or damped velocity (M2, with `beta`)."""
    h = data["horizon_ms"] / 1000.0
    if model == "M0":
        return data["x"], data["y"]
    if model == "M1":
        return data["x"] + data["vx"] * h, data["y"] + data["vy"] * h
    drift = (1 - np.exp(-beta * h)) / beta
    return data["x"] + data["vx"] * drift, data["y"] + data["vy"] * drift


def errors(data: dict[str, np.ndarray], mask: np.ndarray, model: str, beta: float | None = None) -> np.ndarray:
    """Euclidean prediction errors of a model on the masked anchors."""
    px, py = predict({k: v[mask] for k, v in data.items()}, model, beta)
    return np.hypot(data["x_h"][mask] - px, data["y_h"][mask] - py)


def disk_contains(data: dict[str, np.ndarray], mask: np.ndarray, params: MotionParams) -> tuple[np.ndarray, np.ndarray]:
    """Whether each observed future position lies in its reachable disk, and the disk areas."""
    cx, cy, r = reachable_disks(
        data["x"][mask], data["y"][mask], data["vx"][mask], data["vy"][mask], data["horizon_ms"][mask] / 1000.0, params
    )
    return np.hypot(data["x_h"][mask] - cx, data["y_h"][mask] - cy) <= r, np.pi * r * r


def main() -> int:
    """Run the pre-registered XY reachability baseline and write its record."""
    db = Path(SETTINGS["database_path"])
    with ExperimentRun(EXPERIMENT_ID, PARAMS, seed=20261010) as run:
        with duckdb.connect(str(db), read_only=True) as con:
            run.record_inputs(con, SETTINGS["matches"])
            data = load(con)
        run.metrics = evaluate(data)
    print_summary(run.metrics)
    return 0


def evaluate(data: dict[str, np.ndarray]) -> dict:
    """Leave-one-match-out evaluation of the movement models and the calibrated reachable disk."""
    blocks = np.array(
        [f"{m}:{p}:{pl}" for m, p, pl in zip(data["match_id"], data["period"], data["player_id"])], dtype=object
    )
    speed = np.hypot(data["vx"], data["vy"])
    accel = np.hypot(data["vx"] - data["vx_prev"], data["vy"] - data["vy_prev"]) / (PARAMS["accel_lag_ms"] / 1000)
    metrics = {"n_rows": int(len(blocks)), "n_anchors_by_horizon": {}, "folds": []}
    for h in PARAMS["horizons_ms"]:
        metrics["n_anchors_by_horizon"][str(h)] = int((data["horizon_ms"] == h).sum())
    bootstrap = PARAMS["bootstrap"]
    for held_out, train, test in group_splits(data["match_id"]):
        # --- fit on training match only
        beta_errors = {b: errors(data, train, "M2", b).mean() for b in PARAMS["beta_grid"]}
        beta = min(beta_errors, key=beta_errors.get)
        anchor_train = train & (data["horizon_ms"] == PARAMS["coverage_horizon_ms"])
        v_max = float(np.quantile(speed[anchor_train], PARAMS["capacity_quantile"]))
        valid_accel = anchor_train & np.isfinite(accel)
        a_max = float(np.quantile(accel[valid_accel], PARAMS["capacity_quantile"]))
        base = MotionParams(PARAMS["reaction_s"], a_max, v_max)
        scale = calibrate_scale(
            lambda k: disk_contains(data, anchor_train, base.scaled(k))[0], PARAMS["coverage_target"]
        )
        fitted = base.scaled(scale)
        fold = {
            "held_out_match": int(held_out),
            "train_match": int(data["match_id"][train][0]),
            "fitted": {
                "beta": beta,
                "v_max_mps": v_max,
                "a_max_mps2": a_max,
                "coverage_scale": scale,
                "scaled_v_max_mps": fitted.max_speed_mps,
                "scaled_a_max_mps2": fitted.max_accel_mps2,
            },
            "by_horizon": {},
        }
        for h in PARAMS["horizons_ms"]:
            mask = test & (data["horizon_ms"] == h)
            e = {m: errors(data, mask, m, beta if m == "M2" else None) for m in ("M0", "M1", "M2")}
            b = blocks[mask]
            inside, areas = disk_contains(data, mask, fitted)
            entry = {m: summarize_errors(v, b, bootstrap["n"], bootstrap["seed"]) for m, v in e.items()}
            entry["M1_minus_M0_mean"] = paired_block_bootstrap_diff(
                e["M1"], e["M0"], b, bootstrap["n"], bootstrap["seed"]
            )
            entry["M2_minus_M1_median"] = _paired_median(e["M2"], e["M1"], b, bootstrap)
            cov, clo, chi = block_bootstrap_ci(inside.astype(float), b, np.mean, bootstrap["n"], bootstrap["seed"])
            entry["R_coverage"] = {"value": cov, "ci95": [clo, chi]}
            entry["R_mean_area_m2"] = float(areas.mean())
            bands = {}
            sp = speed[mask]
            for lo, hi in zip(PARAMS["speed_bands_mps"][:-1], PARAMS["speed_bands_mps"][1:]):
                band = (sp >= lo) & (sp < hi)
                if band.any():
                    bands[f"{lo}-{hi}"] = {
                        "n": int(band.sum()),
                        "M1_median": float(np.median(e["M1"][band])),
                        "M2_median": float(np.median(e["M2"][band])),
                        "R_coverage": float(inside[band].mean()),
                    }
            entry["by_speed_band"] = bands
            poss = data["in_possession"][mask]
            entry["by_possession"] = {
                label: {
                    "n": int(sel.sum()),
                    "M2_median": float(np.median(e["M2"][sel])),
                    "R_coverage": float(inside[sel].mean()),
                }
                for label, sel in (("in_possession", poss == True), ("out_of_possession", poss == False))  # noqa: E712
                if sel.any()
            }
            fold["by_horizon"][str(h)] = entry
        metrics["folds"].append(fold)
    return metrics


def _paired_median(
    a: ArrayLike, b: ArrayLike, blocks: np.ndarray, bootstrap: dict[str, int]
) -> tuple[float, float, float]:
    """Block-bootstrap median of the paired differences `a - b` with its 95% interval."""
    return block_bootstrap_ci(np.asarray(a) - np.asarray(b), blocks, np.median, bootstrap["n"], bootstrap["seed"])


def print_summary(metrics: dict[str, Any]) -> None:
    """Print the fitted parameters and per-horizon errors and coverage of each fold."""
    print(f"rows={metrics['n_rows']:,} anchors={metrics['n_anchors_by_horizon']}")
    for fold in metrics["folds"]:
        f = fold["fitted"]
        print(
            f"held-out {fold['held_out_match']}: beta={f['beta']} vmax={f['scaled_v_max_mps']:.2f} "
            f"amax={f['scaled_a_max_mps2']:.2f} k={f['coverage_scale']:.3f}"
        )
        for h, e in fold["by_horizon"].items():
            print(
                f"  h={h}ms n={e['M0']['n']:6d} median M0={e['M0']['median']:.2f} M1={e['M1']['median']:.2f} "
                f"M2={e['M2']['median']:.2f} | M2-M1 median {e['M2_minus_M1_median'][0]:+.3f} "
                f"[{e['M2_minus_M1_median'][1]:+.3f},{e['M2_minus_M1_median'][2]:+.3f}] | "
                f"cov={e['R_coverage']['value']:.3f} area={e['R_mean_area_m2']:.1f}"
            )


if __name__ == "__main__":
    # No options: this makes `--help` print usage instead of starting a run that rewrites the record.
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    raise SystemExit(main())
