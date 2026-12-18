"""EXPLORATORY, POST-HOC: does the pass-choice pose gain survive earlier decision times?

Not pre-registered. Designed after the confirmatory pose-arm result (README section 6).
It asks whether the gain reflects the head being turned toward the target while the
pass is executed (release-time aiming) or information present earlier in the
possession.

Common decision set for every offset: passes whose possession began at least 15 tracking
frames (1.5 s) before release, so the carrier already held the ball at every decision
time tested. Offsets of 3 (the pre-registered 0.3 s), 5, 10 and 15 frames before
release. Every other rule (join, features, nested models, bootstrap) is the
pre-registered pose-arm plan.

    python scripts/research/posthoc_pass_choice_offsets.py --offset 10   # one offset per process
    python scripts/research/posthoc_pass_choice_offsets.py --combine
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402

from pose2pitch.research.choice_eval import attach_carrier_vision, evaluate_pose_arm, pose_option_matrix
from pose2pitch.config import SETTINGS
from pose2pitch.research.decisions import load_pass_decisions
from pose2pitch.research.experiment import git_state
from pose2pitch.body.orientation import FacingPolicy
from pose2pitch.space.visual_access import VisionParams

OUT = ROOT / "outputs" / "experiments" / "exp_20261010_pass_choice_xy_v01" / "pose_arm" / "posthoc"
OFFSETS = (3, 5, 10, 15)
MIN_POSSESSION_FRAMES = 15
_VA = {
    k: v
    for k, v in SETTINGS.get("research", {}).get("visual_access", {}).items()
    if k in VisionParams.__dataclass_fields__
}


def common_event_ids(con: duckdb.DuckDBPyConnection, match_id: int) -> set[str]:
    """Possessions long enough for every decision offset, so all offsets use the same decisions."""
    rows = con.execute(
        """SELECT event_id FROM dynamic_events WHERE match_id = ? AND event_type = 'player_possession'
                          AND frame IS NOT NULL AND frame_end IS NOT NULL AND frame_end - frame >= ?""",
        [match_id, MIN_POSSESSION_FRAMES],
    ).fetchall()
    return {str(r[0]) for r in rows}


def run_offset(offset: int, code_state: dict) -> dict:
    """Nested XY vs XY+pose comparison with the decision taken `offset` frames before release."""
    policy = FacingPolicy.from_config(SETTINGS.get("research", {}).get("facing_resolver"))
    vision = VisionParams(**_VA)
    decisions = []
    with duckdb.connect(SETTINGS["database_path"], read_only=True) as con:
        for match in SETTINGS["matches"]:
            keep = common_event_ids(con, match)
            ds = [d for d in load_pass_decisions(con, match, offset)["decisions"] if str(d["event_id"]) in keep]
            decisions += attach_carrier_vision(con, match, ds, policy, vision)
    m = pose_option_matrix(decisions)
    ev = evaluate_pose_arm(m, l2=1.0, n_boot=1000, seed=20261010)
    return {
        "exploratory": True,
        "pre_registered": False,
        "offset_frames": offset,
        "offset_s": offset / 10,
        "min_possession_frames": MIN_POSSESSION_FRAMES,
        "code": code_state,
        "n_decisions": len(decisions),
        "n_eligible": int(m["eligible_decision"].sum()),
        # event ids repeat across matches: decisions are keyed by (match_id, event_id)
        "decision_keys": sorted([int(d["match_id"]), str(d["event_id"])] for d in decisions),
        "folds": [
            {
                k: f.get(k)
                for k in (
                    "held_out_match",
                    "status",
                    "n_test_decisions_eligible",
                    "primary_pose_minus_xy_loglik",
                    "pose_minus_xy_top1",
                    "secondary_pose_minus_established_loglik",
                    "coefficients_standardized",
                )
            }
            | {"models": f.get("models")}
            for f in ev["folds"]
        ],
        "criterion_pattern_met": ev["criterion_met"],
    }


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: run one offset (`--offset`) or combine the offset results (`--combine`)."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--offset", type=int, choices=OFFSETS)
    parser.add_argument("--combine", action="store_true")
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.offset:
        result = run_offset(args.offset, git_state(ROOT))  # code state captured before any work
        (OUT / f"offset_{args.offset:02d}.json").write_text(
            json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8"
        )
        for f in result["folds"]:
            d = f["primary_pose_minus_xy_loglik"]
            print(
                f"offset {args.offset} held-out {f['held_out_match']} n={f['n_test_decisions_eligible']} "
                f"pose-xy loglik {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]"
                if d
                else f"offset {args.offset}: {f['status']}"
            )
        return 0
    if args.combine:
        rows = []
        for off in OFFSETS:
            r = json.loads((OUT / f"offset_{off:02d}.json").read_text())
            for f in r["folds"]:
                rows.append(
                    {
                        "offset_s": r["offset_s"],
                        "held_out_match": f["held_out_match"],
                        "n": f["n_test_decisions_eligible"],
                        "pose_minus_xy_loglik": f["primary_pose_minus_xy_loglik"],
                        "pose_minus_xy_top1": f["pose_minus_xy_top1"],
                        "xy_top1": f["models"]["XY_nested"]["top1"] if f.get("models") else None,
                        "pose_top1": f["models"]["XY_pose_nested"]["top1"] if f.get("models") else None,
                        "angle_from_head_coef": f["coefficients_standardized"]["XY_pose_nested"]["angle_from_head"]
                        if f.get("coefficients_standardized")
                        else None,
                        "p_visible_coef": f["coefficients_standardized"]["XY_pose_nested"]["p_visible"]
                        if f.get("coefficients_standardized")
                        else None,
                    }
                )
        sets = {
            off: {tuple(k) for k in json.loads((OUT / f"offset_{off:02d}.json").read_text())["decision_keys"]}
            for off in OFFSETS
        }
        common = set.intersection(*sets.values())
        summary = {
            "exploratory": True,
            "pre_registered": False,
            "rows": rows,
            "decision_set_sizes": {str(k): len(v) for k, v in sets.items()},
            "intersection_size": len(common),
            "eligible_sizes": {
                str(off): json.loads((OUT / f"offset_{off:02d}.json").read_text())["n_eligible"] for off in OFFSETS
            },
            "code_states": {
                str(off): json.loads((OUT / f"offset_{off:02d}.json").read_text())["code"] for off in OFFSETS
            },
        }
        (OUT / "offsets_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        for row in rows:
            d = row["pose_minus_xy_loglik"]
            t = row["pose_minus_xy_top1"]
            print(
                f"{row['offset_s']:.1f}s held-out {row['held_out_match']} n={row['n']} "
                f"loglik {d[0]:+.3f} [{d[1]:+.3f},{d[2]:+.3f}] "
                f"top1 xy {row['xy_top1'][0]:.3f} -> pose {row['pose_top1'][0]:.3f} "
                f"(d {t[0]:+.3f} [{t[1]:+.3f},{t[2]:+.3f}])  "
                f"coef angle {row['angle_from_head_coef']:+.2f} "
                f"p_vis {row['p_visible_coef']:+.2f}"
            )
        print("decision sets", summary["decision_set_sizes"], "intersection", len(common))
        return 0
    parser.error("give --offset or --combine")


if __name__ == "__main__":
    raise SystemExit(main())
