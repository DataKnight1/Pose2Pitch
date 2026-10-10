"""exp_20261010_pose_coverage_v01 — pose coverage, missingness and quality sensitivity (P1-07; EXP-001/003/009).

Coverage is measured on the 200 ms grid, the only times where both the 10 Hz tracking
and the 25 Hz pose clocks have samples. Unit: detected tracking player-frame.

    python scripts/experiments/run_pose_coverage.py          # refuses unless pose is full
    python scripts/experiments/run_pose_coverage.py --smoke  # partial pose; not evidence
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402

from app.config import SETTINGS  # noqa: E402
from app.db import fetch_arrays  # noqa: E402
from app.experiment import ExperimentRun, data_manifest  # noqa: E402
from app.kinematics import causal_velocity_sql  # noqa: E402
from app.orientation import FacingPolicy, resolve_facing  # noqa: E402
from app.pose_quality import observation_quality  # noqa: E402

EXPERIMENT_ID = "exp_20261010_pose_coverage_v01"
PARAMS = {
    "grid_ms": 200,
    "unit": "detected tracking player-frame on the 200 ms common grid",
    "speed_bands_mps": [0, 2, 5, 99],
    "pitch_thirds": "attack-normalized x: defensive / middle / attacking",
    "error_gates_cm": [10, 15, 20, 25, 30],
    "disagreement_deg": [60, 90],
    "quality_sample": 50000,
    "seed": 20261010,
}

QUERY = f"""
WITH tp AS (
    SELECT match_id, period, timestamp_ms, frame, player_id, x, y, is_detected
    FROM tracking_players WHERE period IS NOT NULL AND timestamp_ms IS NOT NULL AND x IS NOT NULL
      AND match_id IN (SELECT UNNEST(?))
),
kin AS (SELECT *, {causal_velocity_sql(4)} FROM tp),
grid AS (SELECT * FROM kin WHERE is_detected AND timestamp_ms % {PARAMS['grid_ms']} = 0),
pose AS (
    SELECT match_id, period, player_id, timestamp_ms, FIRST(joints_json ORDER BY source_observation) AS joints_json,
           COUNT(*) AS n_entries
    FROM pose_skeletons WHERE match_id IN (SELECT UNNEST(?)) GROUP BY ALL
)
SELECT g.match_id, g.period, g.player_id, pl.team_id, tm.side, g.x, g.y,
       CASE WHEN g.win_n = 5 AND g.win_span_ms = 400 THEN sqrt(g.vx*g.vx + g.vy*g.vy) END AS speed,
       ph.in_possession_phase, ph.out_of_possession_phase, ph.team_in_possession_id,
       p.joints_json IS NOT NULL AND p.joints_json <> 'null' AS pose_present,
       p.n_entries IS NOT NULL AS pose_entry, p.joints_json
FROM grid g
JOIN players pl ON pl.match_id = g.match_id AND pl.player_id = g.player_id
JOIN teams tm ON tm.match_id = g.match_id AND tm.team_id = pl.team_id
LEFT JOIN phases_of_play ph ON ph.match_id = g.match_id AND ph.period = g.period
     AND g.frame >= ph.start_frame AND g.frame < ph.end_frame
LEFT JOIN pose p ON p.match_id = g.match_id AND p.period = g.period AND p.player_id = g.player_id
     AND p.timestamp_ms = g.timestamp_ms
"""


def rate(mask: np.ndarray, present: np.ndarray) -> dict[str, Any]:
    """Count and pose-coverage share of the masked rows."""
    n = int(mask.sum())
    return {"n": n, "pose_coverage": float(present[mask].mean()) if n else None}


def main(argv: list[str] | None = None) -> int:
    """Run the pose coverage and missingness study (P1-07); refuses partial pose unless `--smoke`."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)
    db = Path(SETTINGS["database_path"])
    with duckdb.connect(str(db), read_only=True) as con:
        manifest = data_manifest(con, SETTINGS["matches"])
    full = all(s == "full" for s in manifest["pose_status"].values())
    if not full and not args.smoke:
        print(f"[BLOCKED] pose status {manifest['pose_status']}; use --smoke for a scoped run")
        return 2
    folder = ROOT / "experiments" / EXPERIMENT_ID / ("" if full else "smoke")
    with ExperimentRun(
        EXPERIMENT_ID, {**PARAMS, "mode": "evidence" if full else "smoke"}, seed=PARAMS["seed"], folder=folder
    ) as run:
        with duckdb.connect(str(db), read_only=True) as con:
            run.record_inputs(con, SETTINGS["matches"])
            homes = {
                m: json.loads(con.execute("SELECT home_team_side FROM matches WHERE match_id=?", [m]).fetchone()[0])
                for m in SETTINGS["matches"]
            }
            d = fetch_arrays(con.execute(QUERY, [SETTINGS["matches"], SETTINGS["matches"]]))
        present = np.nan_to_num(np.asarray(d["pose_present"], dtype=float)) > 0
        side_sign = np.array(
            [
                1 if (homes[int(m)][int(p) - 1] == "left_to_right") == (s == "home") else -1
                for m, p, s in zip(d["match_id"], d["period"], d["side"])
            ]
        )
        x_att = d["x"] * side_sign
        third = np.digitize(x_att, [-105 / 6, 105 / 6])
        speed = np.asarray(d["speed"], dtype=float)
        tip = np.asarray(d["team_in_possession_id"], dtype=float)
        has_phase = np.isfinite(tip)
        in_poss = has_phase & (tip == np.asarray(d["team_id"], dtype=float))
        metrics = {
            "not_evidence": not full,
            "pose_status": manifest["pose_status"],
            "n_player_frames": int(len(present)),
            "overall": rate(np.ones(len(present), bool), present),
            "pose_entry_without_joints": int(
                ((np.nan_to_num(np.asarray(d["pose_entry"], dtype=float)) > 0) & ~present).sum()
            ),
        }
        metrics["by_match"] = {str(m): rate(d["match_id"] == m, present) for m in sorted(set(d["match_id"].tolist()))}
        metrics["by_match_period"] = {
            f"{m}:{p}": rate((d["match_id"] == m) & (d["period"] == p), present)
            for m, p in sorted(set(zip(d["match_id"].tolist(), d["period"].tolist())))
        }
        metrics["by_team"] = {str(t): rate(d["team_id"] == t, present) for t in sorted(set(d["team_id"].tolist()))}
        metrics["by_pitch_third_attack_frame"] = {
            name: rate(third == k, present) for k, name in enumerate(("defensive", "middle", "attacking"))
        }
        bands = PARAMS["speed_bands_mps"]
        metrics["by_speed_band"] = {
            f"{lo}-{hi}": rate((speed >= lo) & (speed < hi), present) for lo, hi in zip(bands[:-1], bands[1:])
        }
        metrics["by_possession_state"] = {
            "in_possession": rate(has_phase & in_poss, present),
            "out_of_possession": rate(has_phase & ~in_poss, present),
            "no_phase_ball_out_of_play": rate(~has_phase, present),
        }
        phase_rate = defaultdict(lambda: [0, 0])
        for k in np.flatnonzero(has_phase):
            label = d["in_possession_phase"][k] if in_poss[k] else d["out_of_possession_phase"][k]
            phase_rate[str(label)][0] += 1
            phase_rate[str(label)][1] += int(present[k])
        metrics["by_phase_type_for_player_team"] = {
            k: {"n": v[0], "pose_coverage": v[1] / v[0]} for k, v in sorted(phase_rate.items())
        }
        per_player = defaultdict(lambda: [0, 0])
        for m, pl, pr in zip(d["match_id"], d["player_id"], present):
            per_player[(int(m), int(pl))][0] += 1
            per_player[(int(m), int(pl))][1] += int(pr)
        coverages = np.array([v[1] / v[0] for v in per_player.values() if v[0] >= 50])
        metrics["player_coverage_distribution"] = (
            None
            if not len(coverages)
            else {
                "n_players": int(len(coverages)),
                "min": float(coverages.min()),
                "median": float(np.median(coverages)),
                "max": float(coverages.max()),
            }
        )
        # quality / resolver sensitivity on a seeded sample of pose-present rows
        rng = np.random.default_rng(PARAMS["seed"])
        idx = np.flatnonzero(present)
        idx = rng.choice(idx, size=min(PARAMS["quality_sample"], len(idx)), replace=False) if len(idx) else idx
        parsed = [json.loads(d["joints_json"][i]) for i in idx]
        sensitivity = {}
        for gate in PARAMS["error_gates_cm"]:
            for disagreement in PARAMS["disagreement_deg"]:
                policy = FacingPolicy(max_joint_error_cm=gate, max_disagreement_deg=disagreement)
                statuses = [resolve_facing(j, policy)["status"] for j in parsed]
                sensitivity[f"gate{gate}_dis{disagreement}"] = {
                    s: statuses.count(s) / max(1, len(statuses))
                    for s in ("resolved", "ambiguous", "conflict", "unavailable")
                }
        metrics["facing_sensitivity"] = {"n_sampled": int(len(parsed)), "by_policy": sensitivity}
        flags = defaultdict(int)
        usable = defaultdict(int)
        for j in parsed:
            q = observation_quality(j)
            for f in q["flags"]:
                flags[f] += 1
            for purpose, ok in q["usable"].items():
                usable[purpose] += int(ok)
        metrics["quality_flags_share"] = {k: v / max(1, len(parsed)) for k, v in sorted(flags.items())}
        metrics["usable_share"] = {k: v / max(1, len(parsed)) for k, v in sorted(usable.items())}
        run.metrics = metrics
    print(json.dumps({k: metrics[k] for k in ("not_evidence", "pose_status", "n_player_frames", "overall")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
