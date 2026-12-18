"""POST-HOC robustness check for analysis C of exp_20261010_pose_reachability_ablation_v01.

Not pre-registered. Written after the evidence run because the as-run analysis C compared
an analytic XY disk area (pi r^2, over all test anchors) with a 0.5 m grid-counted pose
area (over a 2,000-anchor seeded sample). This script measures both models with the SAME
grid estimator on the SAME seeded sample, which reproduces the run's random draws exactly.
It uses the scales and pose parameters the run selected (read from its metrics.json),
plus a paired per-anchor block-bootstrap CI for the area difference. The pre-registered
code and outputs are not modified.

    python scripts/research/posthoc_tightness_like_for_like.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402

from pose2pitch.research.ablation import derived
from pose2pitch.research.anchors import attach_pose_features, load_anchors
from pose2pitch.config import SETTINGS
from pose2pitch.research.evaluation import group_splits, paired_block_bootstrap_diff
from pose2pitch.research.experiment import git_state
from pose2pitch.body.orientation import FacingPolicy
from pose2pitch.space.reachability import (
    MotionParams,
    PoseParams,
    arrival_time_xy_pairs,
    reachable_disks,
    turn_penalty_s,
)

EXP = ROOT / "outputs" / "experiments" / "exp_20261010_pose_reachability_ablation_v01"


def grid_area(
    data: dict[str, np.ndarray],
    d: dict[str, np.ndarray],
    i: int,
    params: MotionParams,
    pose: PoseParams | None,
    h: float,
    cell: float,
    tau: float,
) -> float:
    """Area (m^2) of cells reachable by time h; pose=None gives the plain XY model."""
    cx, cy, r = reachable_disks([data["x"][i]], [data["y"][i]], [data["vx"][i]], [data["vy"][i]], [h], params)
    r = float(r[0])
    if r <= 0:
        return 0.0
    g = np.arange(-r, r + cell, cell)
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
    if pose is not None:
        t = t + turn_penalty_s(
            np.full(n, d["facing"][i]),
            data["x"][i] + data["vx"][i] * tau,
            data["y"][i] + data["vy"][i] * tau,
            tx,
            ty,
            pose,
        )
    return float((t <= h).sum() * cell**2)


def main() -> int:
    """Measure XY and pose reachable areas with one grid estimator on the run's seeded sample; write the result."""
    run = json.loads((EXP / "run.json").read_text())
    metrics = json.loads((EXP / "metrics.json").read_text())
    params = json.loads((EXP / "params.json").read_text())
    if metrics.get("not_evidence"):
        print("[FAIL] the ablation run is not an evidence run")
        return 1
    policy = FacingPolicy.from_config(SETTINGS.get("research", {}).get("facing_resolver"))
    with duckdb.connect(SETTINGS["database_path"], read_only=True) as con:
        data = load_anchors(con, SETTINGS["matches"], params["horizons_ms"], params["grid_ms"], with_pose=True)
    data = attach_pose_features(data, policy)
    resolved = np.array([s == "resolved" for s in data["facing_status"]], dtype=bool)
    data = {k: v[resolved] for k, v in data.items()}
    blocks = np.array(
        [f"{m}:{p}:{pl}" for m, p, pl in zip(data["match_id"], data["period"], data["player_id"])], dtype=object
    )
    motion = MotionParams(**params["motion_reference"])
    tau, cell, seed = motion.reaction_s, params["area_cell_m"], params["bootstrap"]["seed"]
    # Reproduce evaluate_tightness exactly: same derived features, folds and rng call order.
    rng = np.random.default_rng(seed)
    d = derived(data)
    usable = np.isfinite(d["facing"])
    groups = np.asarray(data["match_id"], dtype=object)
    run_folds = {f["held_out"]: f for f in metrics["C_tightness"]["folds"]}
    out = {
        "posthoc": True,
        "pre_registered": False,
        "source_run_git_commit": run["git_commit"],
        "code": git_state(ROOT),
        "estimator": f"grid count, {cell} m cells, same seeded test sample for both models",
        "folds": [],
    }
    for held_out, tr_all, te_all in group_splits(groups):
        tr_all, te_all = tr_all & usable, te_all & usable
        rf = run_folds[str(held_out)]
        fold = {"held_out": str(held_out), "by_horizon": {}}
        for h_ms in params["horizons_ms"]:
            h = h_ms / 1000.0
            tr, te = tr_all & (data["horizon_ms"] == h_ms), te_all & (data["horizon_ms"] == h_ms)
            if tr.sum() < 20 or te.sum() < 20:
                continue
            rng.choice(np.flatnonzero(tr), size=min(params["area_sample"], int(tr.sum())), replace=False)  # sample_tr
            sample_te = rng.choice(np.flatnonzero(te), size=min(params["area_sample"], int(te.sum())), replace=False)
            r = rf["by_horizon"][str(h_ms)]
            pose = PoseParams(**r["pose_params"])
            xy_params, pose_params = motion.scaled(r["xy_scale"]), motion.scaled(r["pose_scale"])
            pose_area = np.array([grid_area(data, d, i, pose_params, pose, h, cell, tau) for i in sample_te])
            xy_grid = np.array([grid_area(data, d, i, xy_params, None, h, cell, tau) for i in sample_te])
            _, _, rad = reachable_disks(
                data["x"][sample_te],
                data["y"][sample_te],
                data["vx"][sample_te],
                data["vy"][sample_te],
                np.full(len(sample_te), h),
                xy_params,
            )
            xy_analytic_sample = np.pi * rad * rad
            diff = paired_block_bootstrap_diff(pose_area, xy_grid, blocks[sample_te], params["bootstrap"]["n"], seed)
            fold["by_horizon"][str(h_ms)] = {
                "n_sample": int(len(sample_te)),
                "pose_mean_area_m2": float(pose_area.mean()),
                "reproduces_run_pose_area": bool(abs(pose_area.mean() - r["pose_mean_area_m2"]) < 1e-6),
                "xy_grid_mean_area_m2": float(xy_grid.mean()),
                "xy_analytic_mean_area_same_sample_m2": float(xy_analytic_sample.mean()),
                "xy_analytic_mean_area_all_test_m2_as_run": r["xy_mean_area_m2"],
                "pose_minus_xy_grid_area_m2": diff,
                "pose_minus_xy_grid_relative": float(pose_area.mean() / xy_grid.mean() - 1) if xy_grid.mean() else None,
                "coverage_as_run": {"xy": r["xy_coverage"], "pose": r["pose_coverage"]},
                "pose_calibration_saturated": r["pose_calibration_saturated"],
            }
            print(
                held_out,
                h_ms,
                {
                    k: (round(v, 4) if isinstance(v, float) else v)
                    for k, v in fold["by_horizon"][str(h_ms)].items()
                    if k not in ("coverage_as_run",)
                },
                flush=True,
            )
        out["folds"].append(fold)
    folder = EXP / "posthoc"
    folder.mkdir(exist_ok=True)
    (folder / "tightness_like_for_like.json").write_text(
        json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(f"-> {folder / 'tightness_like_for_like.json'}")
    return 0


if __name__ == "__main__":
    # No options: this makes `--help` print usage instead of starting a run that rewrites the record.
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    raise SystemExit(main())
