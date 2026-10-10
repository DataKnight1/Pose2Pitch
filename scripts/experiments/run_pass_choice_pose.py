"""Pose arm of exp_20261010_pass_choice_xy_v01 (P3-06), pre-registered.

The plan is the experiment README, section "Pose-arm analysis plan".

Evidence run (requires the full verified pose archive for BOTH matches):
    python scripts/experiments/run_pass_choice_pose.py
Pipeline smoke test on whatever pose is stored (results flagged not_evidence):
    python scripts/experiments/run_pass_choice_pose.py --smoke
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402

from app.choice_eval import (  # noqa: E402
    CHOICE_POSE_VERSION,
    MAX_POSE_OFFSET_MS,
    POSE_OPTION_FEATURES,
    attach_carrier_vision,
    evaluate_pose_arm,
    missingness_descriptives,
    pose_option_matrix,
)
from app.config import SETTINGS  # noqa: E402
from app.decisions import DECISIONS_VERSION, OPTION_FEATURES, load_pass_decisions  # noqa: E402
from app.experiment import ExperimentRun, data_manifest  # noqa: E402
from app.opportunities import OPPORTUNITIES_VERSION  # noqa: E402
from app.orientation import RESOLVER_VERSION, FacingPolicy  # noqa: E402
from app.visual_access import VisionParams, params_dict  # noqa: E402

EXPERIMENT_ID = "exp_20261010_pass_choice_xy_v01"
_VA = {
    k: v
    for k, v in SETTINGS.get("research", {}).get("visual_access", {}).items()
    if k in VisionParams.__dataclass_fields__
}
VISION = VisionParams(**_VA)
PARAMS = {
    "arm": "pose",
    "choice_pose_version": CHOICE_POSE_VERSION,
    "decisions_version": DECISIONS_VERSION,
    "opportunities_version": OPPORTUNITIES_VERSION,
    "facing_resolver": RESOLVER_VERSION,
    "decision_offset_frames": 3,
    "xy_features": list(OPTION_FEATURES),
    "pose_features": list(POSE_OPTION_FEATURES),
    "max_pose_offset_ms": MAX_POSE_OFFSET_MS,
    "vision": params_dict(VISION),
    "l2": 1.0,
    "bootstrap": {"n": 1000, "seed": 20261010, "blocks": "match,period,carrier"},
    "split": "leave_one_match_out",
    "criterion": "primary_pose_minus_xy_loglik CI low > 0 on both held-out matches (nested models, eligible decisions)",
}


def main(argv: list[str] | None = None) -> int:
    """Run the pre-registered pose arm (P3-06); refuses partial pose unless `--smoke` (flagged not_evidence)."""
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
    folder = ROOT / "experiments" / EXPERIMENT_ID / "pose_arm" / ("" if full else "smoke")
    b = PARAMS["bootstrap"]
    with ExperimentRun(
        EXPERIMENT_ID, {**PARAMS, "mode": "evidence" if full else "smoke"}, seed=b["seed"], folder=folder
    ) as run:
        decisions, excluded = [], {}
        with duckdb.connect(str(db), read_only=True) as con:
            run.record_inputs(con, SETTINGS["matches"])
            for match in SETTINGS["matches"]:
                r = load_pass_decisions(con, match, PARAMS["decision_offset_frames"])
                excluded[str(match)] = r["excluded"]
                decisions += attach_carrier_vision(con, match, r["decisions"], policy, VISION, MAX_POSE_OFFSET_MS)
        m = pose_option_matrix(decisions)
        status_counts: dict[str, dict[str, int]] = {}
        for d in decisions:
            per_match = status_counts.setdefault(str(d["match_id"]), {})
            per_match[d["pose"]["status"]] = per_match.get(d["pose"]["status"], 0) + 1
        eligible = [d for d in decisions if d["pose"]["status"] == "eligible"]
        chosen_vis = [o["p_visible"] for d in eligible for o in d["options"] if o["chosen"]]
        other_vis = [o["p_visible"] for d in eligible for o in d["options"] if not o["chosen"]]
        htd = [
            abs(d["pose"]["head_torso_delta_deg"]) for d in eligible if d["pose"]["head_torso_delta_deg"] is not None
        ]
        metrics = {
            "not_evidence": not full,
            "note": None
            if full
            else "Smoke test on partial pose (official sample); metrics are not evidence and must not be cited.",
            "pose_status": manifest["pose_status"],
            "n_decisions": len(decisions),
            "excluded": excluded,
            "pose_status_counts": status_counts,
            "eligible_share": float(len(eligible) / len(decisions)) if decisions else None,
            "pose_offset_ms_counts": {
                str(k): int(v)
                for k, v in zip(*np.unique([d["pose"]["offset_ms"] for d in eligible], return_counts=True))
            }
            if eligible
            else {},
            "head_method_counts": {
                str(k): int(v)
                for k, v in zip(*np.unique([d["pose"]["head_method"] for d in eligible], return_counts=True))
            }
            if eligible
            else {},
            "median_head_spread_deg": float(np.median([d["pose"]["spread_deg"] for d in eligible]))
            if eligible
            else None,
            "descriptive_p_visible": {
                "chosen_mean": float(np.mean(chosen_vis)) if chosen_vis else None,
                "not_chosen_mean": float(np.mean(other_vis)) if other_vis else None,
            },
            "descriptive_head_torso_decoupling_deg": {"n": len(htd), "median": float(np.median(htd)) if htd else None},
            "missingness": missingness_descriptives(decisions),
            "evaluation": evaluate_pose_arm(m, l2=PARAMS["l2"], n_boot=b["n"], seed=b["seed"]),
        }
        metrics["criterion_met"] = bool(full and metrics["evaluation"]["criterion_met"])
        run.metrics = metrics
    print(
        f"mode={'evidence' if full else 'smoke'} decisions={len(decisions):,} eligible={len(eligible):,} "
        f"status={status_counts} criterion_met={metrics['criterion_met']} -> {folder}"
    )
    for fold in metrics["evaluation"]["folds"]:
        if fold.get("status") != "evaluated":
            print(
                f"  held-out {fold['held_out_match']}: {fold['status']} "
                f"(eligible test {fold['n_test_decisions_eligible']})"
            )
            continue
        d = fold["primary_pose_minus_xy_loglik"]
        print(
            f"  held-out {fold['held_out_match']}: n={fold['n_test_decisions_eligible']} "
            f"pose-xy loglik {d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}]"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
