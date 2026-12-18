"""Run the frozen Defensive Twin engagement study on the configured full-pose matches."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402

from pose2pitch.config import SETTINGS
from pose2pitch.twin.defensive_research import (
    ARMS,
    CORE_FEATURES,
    EXPERIMENT_ID,
    HORIZONS_MS,
    PRIMARY_HORIZON_MS,
    ResearchPolicy,
    engagement_inputs,
    evaluate_engagements,
)
from pose2pitch.research.experiment import ExperimentRun, data_manifest
from pose2pitch.body.orientation import FacingPolicy, resolve_facing
from pose2pitch.space.visual_access import head_estimate, target_access

ANCHOR_RULE = "engagement_start_m3p3"
POSE_MAX_AGE_MS = 39
POSE_HISTORY_MS = 120
JOINT_ERROR_CM = 15.0
STRICT_JOINT_ERROR_CM = 12.0

ANCHOR_SQL = """
WITH selected AS (
    SELECT w.match_id, w.event_id, w.period, w.player_id, w.team_id, w.anchor_timestamp_ms AS timestamp_ms,
           TRY_CAST(JSON_EXTRACT_STRING(e.raw_json, '$.player_in_possession_id') AS BIGINT) AS carrier_id,
           JSON_EXTRACT_STRING(e.raw_json, '$.team_in_possession_phase_type') AS phase,
           JSON_EXTRACT_STRING(e.raw_json, '$.associated_player_possession_event_id') AS possession_event_id
    FROM event_window w
    JOIN dynamic_events e USING(match_id, event_id, period)
    WHERE w.match_id IN (SELECT UNNEST(?)) AND w.selection_rule = ?
    QUALIFY row_number() OVER (
        PARTITION BY w.match_id, w.period, w.player_id, w.anchor_timestamp_ms ORDER BY w.event_id
    ) = 1
)
SELECT a.*, t.side AS defender_side,
       d.x_m AS x, d.y_m AS y, d.vx_mps AS vx, d.vy_mps AS vy,
       (d.vx_mps - p.vx_mps) / 0.5 AS ax, (d.vy_mps - p.vy_mps) / 0.5 AS ay,
       c.x_m AS cx, c.y_m AS cy,
       CASE json_extract_string(TRY_CAST(m.home_team_side AS JSON), '$[' || CAST(a.period - 1 AS VARCHAR) || ']')
           WHEN 'left_to_right' THEN CASE WHEN t.side = 'home' THEN -1 ELSE 1 END
           WHEN 'right_to_left' THEN CASE WHEN t.side = 'home' THEN 1 ELSE -1 END
       END AS goalward_sign
FROM selected a
LEFT JOIN matches m USING (match_id)
LEFT JOIN teams t USING (match_id, team_id)
LEFT JOIN player_kinematics_10hz d ON d.match_id = a.match_id AND d.period = a.period AND d.player_id = a.player_id
        AND d.timestamp_ms = a.timestamp_ms AND d.is_detected AND d.velocity_window_detected
LEFT JOIN player_kinematics_10hz p ON p.match_id = a.match_id AND p.period = a.period AND p.player_id = a.player_id
        AND p.timestamp_ms = a.timestamp_ms - 500 AND p.is_detected AND p.velocity_window_detected
LEFT JOIN players cteam ON cteam.match_id = a.match_id AND cteam.player_id = a.carrier_id AND cteam.team_id <> a.team_id
LEFT JOIN player_kinematics_10hz c ON c.match_id = a.match_id AND c.period = a.period AND c.player_id = cteam.player_id
        AND c.timestamp_ms = a.timestamp_ms AND c.is_detected
ORDER BY a.match_id, a.period, a.timestamp_ms, a.event_id
"""

POSE_SQL = """
WITH requested AS (
    SELECT DISTINCT a.match_id, a.period, a.player_id, a.timestamp_ms AS anchor_ms, a.timestamp_ms - lag.ms AS wanted
    FROM research_anchors a CROSS JOIN UNNEST(range(0, ?)) lag(ms)
    WHERE a.kinematic_eligible
)
SELECT p.match_id, p.period, p.player_id, a.anchor_ms, p.timestamp_ms, p.joints_json
FROM requested a
JOIN pose_skeletons p ON p.match_id = a.match_id AND p.period = a.period AND p.player_id = a.player_id
        AND p.timestamp_ms = a.wanted
WHERE p.joints_json IS NOT NULL AND p.joints_json <> 'null'
QUALIFY row_number() OVER (PARTITION BY p.match_id, p.period, p.player_id, a.anchor_ms, p.timestamp_ms
                          ORDER BY p.source_observation) = 1
ORDER BY p.match_id, p.period, p.player_id, a.anchor_ms, p.timestamp_ms
"""

OUTCOME_SQL = """
WITH targets AS (
    SELECT a.*, h.ms AS horizon_ms, a.timestamp_ms + h.ms AS t_end
    FROM research_anchors a CROSS JOIN UNNEST(?) h(ms)
    WHERE a.kinematic_eligible
), possessions AS (
    SELECT match_id, period, event_id, player_id, team_id, timestamp_ms, end_timestamp_ms,
           JSON_EXTRACT_STRING(raw_json, '$.start_type') AS reception,
           JSON_EXTRACT_STRING(raw_json, '$.end_type') AS release
    FROM dynamic_events
    WHERE event_type = 'player_possession'
)
SELECT a.*, d.x_m AS end_x, d.y_m AS end_y,
       CASE WHEN d.velocity_window_detected THEN d.speed_mps END AS end_speed_mps,
       c.x_m AS end_cx, c.y_m AS end_cy, ball.possession_group AS end_possession_group,
       CASE
           WHEN recv.reception = 'pass_reception' THEN FALSE
           WHEN recv.reception = 'pass_interception' AND recv.team_id = a.team_id THEN TRUE
       END AS pass_interception
FROM targets a
JOIN player_kinematics_10hz d ON d.match_id = a.match_id AND d.period = a.period AND d.player_id = a.player_id
        AND d.timestamp_ms = a.t_end AND d.is_detected AND d.x_m IS NOT NULL AND d.y_m IS NOT NULL
LEFT JOIN player_kinematics_10hz c ON c.match_id = a.match_id AND c.period = a.period AND c.player_id = a.carrier_id
        AND c.timestamp_ms = a.t_end AND c.is_detected
LEFT JOIN tracking_ball ball ON ball.match_id = a.match_id AND ball.period = a.period AND ball.timestamp_ms = a.t_end
LEFT JOIN possessions pass ON pass.match_id = a.match_id AND pass.period = a.period AND pass.player_id = a.carrier_id
    AND pass.event_id = a.possession_event_id AND pass.release = 'pass'
    AND pass.end_timestamp_ms >= a.timestamp_ms AND pass.end_timestamp_ms < a.t_end
LEFT JOIN LATERAL (
    SELECT x.reception, x.team_id
    FROM possessions x
    WHERE x.match_id = a.match_id AND x.period = a.period AND x.event_id <> pass.event_id
      AND x.timestamp_ms >= pass.end_timestamp_ms AND x.timestamp_ms <= a.t_end
    ORDER BY x.timestamp_ms, x.event_id LIMIT 1
) recv ON TRUE
ORDER BY a.match_id, a.period, a.timestamp_ms, a.event_id, a.horizon_ms
"""

OCCLUSION_SQL = """
SELECT a.match_id, a.period, a.player_id, a.timestamp_ms, t.x, t.y
FROM research_anchors a
JOIN tracking_players t ON t.match_id = a.match_id AND t.period = a.period AND t.timestamp_ms = a.timestamp_ms
WHERE a.kinematic_eligible AND t.is_detected AND t.x IS NOT NULL AND t.y IS NOT NULL
    AND t.player_id <> a.player_id AND t.player_id <> a.carrier_id
ORDER BY a.match_id, a.period, a.timestamp_ms, a.player_id, t.player_id
"""


def _key(row: Mapping[str, Any]) -> tuple[int, int, int, int]:
    """Identify an engagement by match, period, original player and anchor time."""
    return row["match_id"], row["period"], row["player_id"], row.get("anchor_ms", row["timestamp_ms"])


def _records(cursor: duckdb.DuckDBPyConnection) -> list[dict]:
    """Materialize a bounded query result as rows keyed by column name."""
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _kinematics_ok(row: Mapping[str, Any]) -> bool:
    """Test whether defender and carrier geometry and motion inputs are finite."""
    names = ("x", "y", "cx", "cy", "vx", "vy", "ax", "ay")
    return all(row[k] is not None and math.isfinite(row[k]) for k in names) and (row["x"], row["y"]) != (
        row["cx"],
        row["cy"],
    )


def _load_anchors(con: duckdb.DuckDBPyConnection, match_ids: list[int]) -> list[dict]:
    """Materialize the prespecified engagement cohort and its tracking eligibility."""
    con.execute("CREATE TEMP TABLE research_anchors AS " + ANCHOR_SQL, [match_ids, ANCHOR_RULE])
    con.execute("ALTER TABLE research_anchors ADD COLUMN kinematic_eligible BOOLEAN")
    con.execute("""
        UPDATE research_anchors SET kinematic_eligible =
          coalesce(isfinite(x) AND isfinite(y) AND isfinite(cx) AND isfinite(cy)
                   AND isfinite(vx) AND isfinite(vy) AND isfinite(ax) AND isfinite(ay) AND (x <> cx OR y <> cy), FALSE)
    """)
    return _records(con.execute("SELECT * FROM research_anchors ORDER BY match_id, period, timestamp_ms, event_id"))


def _prepare_inputs(
    anchors: Sequence[dict],
    history: Mapping[tuple, list[dict]],
    occluders: Mapping[tuple, list[tuple[float, float]]],
    joint_error_cm: float,
) -> tuple[dict[tuple, tuple[dict, float]], dict[str, dict]]:
    """Build causal posture and tracking predictors under one joint-quality gate."""
    from pose2pitch.body.biomechanics import BiomechanicsPolicy, PoseObservation, posture_series

    facing_policy = FacingPolicy(max_joint_error_cm=joint_error_cm)
    pose_policy = BiomechanicsPolicy(max_joint_error_cm=joint_error_cm)
    result = {}
    coverage: dict[str, dict[str, Any]] = {}
    for row in anchors:
        key = _key(row)
        match = str(row["match_id"])
        counts = coverage.setdefault(
            match,
            {
                "anchors": 0,
                "tracking_eligible": 0,
                "causal_pose": 0,
                "complete_features": 0,
                "pose_missing": {},
                "phase": {},
            },
        )
        counts["anchors"] += 1
        phase = row["phase"] or "unknown"
        stratum = counts["phase"].setdefault(phase, {"anchors": 0, "tracking_eligible": 0, "complete_features": 0})
        stratum["anchors"] += 1
        if not _kinematics_ok(row):
            continue
        counts["tracking_eligible"] += 1
        stratum["tracking_eligible"] += 1
        observations = history.get(key, [])
        if not observations or row["timestamp_ms"] - observations[-1]["timestamp_ms"] > POSE_MAX_AGE_MS:
            continue
        counts["causal_pose"] += 1
        velocity = (row["vx"], row["vy"])
        sample = observations[-1]["joints"]
        series = [
            PoseObservation(
                row["period"],
                s["timestamp_ms"],
                s["joints"],
                player_id=row["player_id"],
                velocity_xy_mps=velocity if s is observations[-1] else None,
            )
            for s in observations
        ]
        posture = posture_series(series, policy=pose_policy, facing_policy=facing_policy)[-1]["features"]
        # Both shoulder and hip chirality may resolve torso without borrowing a head cue.
        torso_joints = {name: sample[name] for name in ("lShoulder", "rShoulder", "lHip", "rHip") if name in sample}
        torso = resolve_facing(torso_joints, facing_policy).get("facing_deg")
        head = head_estimate(sample, policy=facing_policy)
        position, carrier = (row["x"], row["y"]), (row["cx"], row["cy"])
        visibility = target_access(position, head, [carrier], occluders.get(key, ()), math.hypot(*velocity))[0]
        inputs = engagement_inputs(
            position,
            velocity,
            (row["ax"], row["ay"]),
            carrier,
            posture,
            torso_facing_deg=torso,
            carrier_visual_access=visibility["p_visible"],
        )
        if inputs is None:
            continue
        features, _ = inputs
        missing = [name for name in CORE_FEATURES if features.get(name) is None]
        for name in missing:
            counts["pose_missing"][name] = counts["pose_missing"].get(name, 0) + 1
        if not missing:
            counts["complete_features"] += 1
            stratum["complete_features"] += 1
        result[key] = inputs
    return result, coverage


def _movement_rows(outcomes: Sequence[dict], inputs: Mapping[tuple, tuple[dict, float]]) -> list[dict]:
    """Join causal inputs to observed horizon endpoints for evaluation."""
    results = []
    for row in outcomes:
        key = _key(row)
        if key not in inputs:
            continue
        features, bearing = inputs[key]
        angle = math.radians(bearing)
        dx, dy = row["end_x"] - row["x"], row["end_y"] - row["y"]
        c, s = math.cos(angle), math.sin(angle)
        carrier_present = row["end_cx"] is not None and row["end_cy"] is not None
        own = row["defender_side"]
        possession = row["end_possession_group"]
        results.append(
            {
                "match_id": row["match_id"],
                "period": row["period"],
                "timestamp_ms": row["timestamp_ms"],
                "horizon_ms": row["horizon_ms"],
                "phase": row["phase"],
                "features": features,
                "displacement": (c * dx + s * dy, -s * dx + c * dy),
                "end_speed_mps": row["end_speed_mps"],
                "end_separation_m": math.hypot(row["end_x"] - row["end_cx"], row["end_y"] - row["end_cy"])
                if carrier_present
                else None,
                "carrier_goalward_progress_m": row["goalward_sign"] * (row["end_cx"] - row["cx"])
                if carrier_present and row["goalward_sign"] is not None
                else None,
                "defender_team_possession": possession == f"{own} team"
                if own in {"home", "away"} and possession in {"home team", "away team"}
                else None,
                "pass_interception": row["pass_interception"],
            }
        )
    return results


def run_evaluation(con: duckdb.DuckDBPyConnection, match_ids: list[int], policy: ResearchPolicy) -> dict:
    """Materialize the study cohort in temporary tables and evaluate the frozen comparisons."""
    started = perf_counter()
    anchors = _load_anchors(con, match_ids)
    history: dict[tuple, list[dict]] = {}
    for row in _records(con.execute(POSE_SQL, [POSE_HISTORY_MS])):
        history.setdefault(_key(row), []).append(
            {"timestamp_ms": row["timestamp_ms"], "joints": json.loads(row["joints_json"])}
        )
    occluders: dict[tuple, list[tuple[float, float]]] = {}
    for row in _records(con.execute(OCCLUSION_SQL)):
        occluders.setdefault(_key(row), []).append((row["x"], row["y"]))
    outcomes = _records(con.execute(OUTCOME_SQL, [list(HORIZONS_MS)]))
    prepared = perf_counter()
    features, coverage = _prepare_inputs(anchors, history, occluders, JOINT_ERROR_CM)
    strict, strict_coverage = _prepare_inputs(anchors, history, occluders, STRICT_JOINT_ERROR_CM)
    assembled = perf_counter()
    result = evaluate_engagements(_movement_rows(outcomes, features), match_ids, policy)
    strict_primary = [row for row in outcomes if row["horizon_ms"] == PRIMARY_HORIZON_MS]
    strict_folds = evaluate_engagements(_movement_rows(strict_primary, strict), match_ids, policy)["folds"]
    for current, sensitivity in zip(result["folds"], strict_folds, strict=True):
        value = sensitivity["horizons"][str(PRIMARY_HORIZON_MS)]
        current["strict_joint_gate"] = {key: value[key] for key in ("status", "n_train", "n_test")}
        if value["status"] == "evaluated":
            current["strict_joint_gate"]["posture_vs_xy_mae_m"] = value["movement"]["M2"]["vs_m0_mae_m"]
    result.update(
        coverage={"default": coverage, "strict": strict_coverage},
        latency_s={
            "data_queries": prepared - started,
            "feature_extraction": assembled - prepared,
            "analysis": perf_counter() - assembled,
        },
    )
    return result


def _json_safe(value: Any) -> Any:
    """Convert unavailable numeric results to explicit JSON nulls."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(v) for key, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_safe(v) for v in value]
    return value


def main(argv: list[str] | None = None) -> int:
    """Run the full-data experiment from a clean revision, or record a labelled development run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(SETTINGS["database_path"]))
    parser.add_argument("--output", type=Path, help="write a new experiment record to this directory")
    parser.add_argument("--exploratory", action="store_true", help="allow local changes and flag outputs non-citable")
    args = parser.parse_args(argv)
    folder = args.output or ROOT / "outputs" / "experiments" / EXPERIMENT_ID / ("posthoc" if args.exploratory else "")
    if (folder / "run.json").exists():
        parser.error(f"run record already exists in {folder}; select a new --output directory")
    state = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True, check=True
    )
    if state.stdout.strip() and not args.exploratory:
        parser.error("a clean source revision is required; --exploratory marks local development results non-citable")
    match_ids = [int(value) for value in SETTINGS["matches"]]
    policy = ResearchPolicy()
    params = {
        "policy": asdict(policy),
        "horizons_ms": list(HORIZONS_MS),
        "arm_features": ARMS,
        "anchor_rule": ANCHOR_RULE,
        "pose_max_age_ms": POSE_MAX_AGE_MS,
        "pose_history_ms": POSE_HISTORY_MS,
        "joint_error_cm": JOINT_ERROR_CM,
        "strict_joint_error_cm": STRICT_JOINT_ERROR_CM,
        "mode": "local_development" if args.exploratory else "clean_exploratory_follow_up",
        "source_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "pose2pitch/twin/defensive_research.py",
                "pose2pitch/body/biomechanics.py",
                "scripts/research/run_defensive_twin.py",
            )
        },
    }
    with duckdb.connect(str(args.database.resolve()), read_only=True) as con:
        manifest = data_manifest(con, match_ids)
        verified = {
            file["match_id"]
            for file in manifest["files"]
            if file["role"] == "bodypose" and file["sha256"] and file["verified_against"] == "upstream_manifest"
        }
        if set(match_ids) != verified:
            parser.error(
                f"verified full pose archives are required for every configured match, found {sorted(verified)}"
            )
        with ExperimentRun(EXPERIMENT_ID, params, seed=policy.bootstrap_seed, folder=folder) as run:
            run.record_inputs(con, match_ids)
            run.metrics = _json_safe(run_evaluation(con, match_ids, policy))
            run.metrics["not_evidence"] = args.exploratory
    primary = str(PRIMARY_HORIZON_MS)
    for fold in run.metrics["folds"]:
        item = fold["horizons"][primary]
        print(f"held_out={fold['held_out_match']} n_test={item['n_test']} status={item['status']}")
    print(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
