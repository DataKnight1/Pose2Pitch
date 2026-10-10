"""exp_20261010_pose_reachability_ablation_v01 — pre-registered; see the experiment README.

Evidence run (requires the full verified pose archive for BOTH matches):
    python scripts/experiments/run_pose_reachability_ablation.py
Pipeline smoke test on whatever pose is stored (results flagged not_evidence):
    python scripts/experiments/run_pose_reachability_ablation.py --smoke
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402

from app.ablation import (  # noqa: E402
    ABLATION_VERSION,
    evaluate_direction_change,
    evaluate_displacement,
    evaluate_tightness,
    missingness_summary,
)
from app.anchors import ANCHORS_VERSION, attach_pose_features, load_anchors  # noqa: E402
from app.config import SETTINGS  # noqa: E402
from app.experiment import ExperimentRun, data_manifest  # noqa: E402
from app.orientation import RESOLVER_VERSION, FacingPolicy  # noqa: E402
from app.reachability import MotionParams, PoseParams  # noqa: E402

EXPERIMENT_ID = "exp_20261010_pose_reachability_ablation_v01"
PARAMS = {
    "anchors_version": ANCHORS_VERSION,
    "ablation_version": ABLATION_VERSION,
    "facing_resolver": RESOLVER_VERSION,
    "horizons_ms": [500, 1000, 1500, 2000],
    "grid_ms": 1000,
    "l2": 1.0,
    "motion_reference": {"reaction_s": 0.2, "max_accel_mps2": 7.0, "max_speed_mps": 8.0},
    "pose_grid": {"free_angle_deg": [30, 45, 60], "turn_rate_deg_s": [300, 500, 800]},
    "coverage_target": 0.95,
    "area_cell_m": 0.5,
    "area_sample": 2000,
    "selection_sample": 200,
    "bootstrap": {"n": 1000, "seed": 20261010, "blocks": "match,period,player"},
    "split": "leave_one_match_out",
}


def main(argv: list[str] | None = None) -> int:
    """Run the pre-registered pose ablation (P2-07); refuses partial pose unless `--smoke`."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="run on partial pose; results flagged not_evidence")
    args = parser.parse_args(argv)
    policy = FacingPolicy.from_config(SETTINGS.get("research", {}).get("facing_resolver"))
    db = Path(SETTINGS["database_path"])
    with duckdb.connect(str(db), read_only=True) as con:
        manifest = data_manifest(con, SETTINGS["matches"])
    full = all(status == "full" for status in manifest["pose_status"].values())
    if not full and not args.smoke:
        print(
            f"[BLOCKED] pose status {manifest['pose_status']}: the evidence run needs the full verified archive "
            "for every match. Use --smoke for a pipeline check."
        )
        return 2
    folder = ROOT / "experiments" / EXPERIMENT_ID / ("smoke" if not full else "")
    params = {**PARAMS, "mode": "evidence" if full else "smoke"}
    with ExperimentRun(EXPERIMENT_ID, params, seed=20261010, folder=folder) as run:
        with duckdb.connect(str(db), read_only=True) as con:
            run.record_inputs(con, SETTINGS["matches"])
            data = load_anchors(con, SETTINGS["matches"], PARAMS["horizons_ms"], PARAMS["grid_ms"], with_pose=True)
        data = attach_pose_features(data, policy)
        resolved = np.array([s == "resolved" for s in data["facing_status"]], dtype=bool)
        blocks = np.array(
            [f"{m}:{p}:{pl}" for m, p, pl in zip(data["match_id"], data["period"], data["player_id"])], dtype=object
        )
        subset = {k: v[resolved] for k, v in data.items()}
        in_sample = len(set(subset["match_id"].tolist())) < 2
        b = PARAMS["bootstrap"]
        motion = MotionParams(**PARAMS["motion_reference"])
        grid = [
            PoseParams(free_angle_deg=f, turn_rate_deg_s=w)
            for f in PARAMS["pose_grid"]["free_angle_deg"]
            for w in PARAMS["pose_grid"]["turn_rate_deg_s"]
        ]
        metrics = {
            "not_evidence": not full,
            "note": None
            if full
            else "Smoke test on partial pose (official sample); metrics are not evidence and must not be cited.",
            "pose_status": manifest["pose_status"],
            "n_anchor_rows": int(len(blocks)),
            "n_rows_pose_present": int(np.sum(data["pose_present"])),
            "n_rows_facing_resolved": int(resolved.sum()),
            "facing_status_counts": {
                s: int(np.sum(data["facing_status"] == s)) for s in set(data["facing_status"].tolist())
            },
            "in_sample_fallback": in_sample,
            "D_missingness": missingness_summary(data),
        }
        if resolved.sum():
            metrics["A_direction_change"] = evaluate_direction_change(
                subset,
                subset["match_id"],
                blocks[resolved],
                l2=PARAMS["l2"],
                n_boot=b["n"],
                seed=b["seed"],
                in_sample=in_sample,
            )
            metrics["B_displacement"] = evaluate_displacement(
                subset, subset["match_id"], blocks[resolved], PARAMS["horizons_ms"], b["n"], b["seed"], in_sample
            )
            metrics["C_tightness"] = evaluate_tightness(
                subset,
                subset["match_id"],
                blocks[resolved],
                motion,
                grid,
                PARAMS["horizons_ms"],
                PARAMS["coverage_target"],
                PARAMS["area_cell_m"],
                PARAMS["area_sample"],
                b["seed"],
                in_sample,
                PARAMS["selection_sample"],
            )
        run.metrics = metrics
    print(
        f"mode={params['mode']} rows={metrics['n_anchor_rows']:,} pose_present={metrics['n_rows_pose_present']:,} "
        f"resolved={metrics['n_rows_facing_resolved']:,} -> {folder}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
