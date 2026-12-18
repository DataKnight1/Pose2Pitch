"""Evaluate PAD-PC coverage and later containment from both full-pose matches."""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402

from app.biomechanics import posture  # noqa: E402
from app.config import SETTINGS  # noqa: E402
from app.defensive_vision import DEFENSIVE_VISION_VERSION, VisualPlayer, visual_intelligence  # noqa: E402
from app.evaluation import auc, brier, fit_logistic, log_loss, paired_block_bootstrap_diff  # noqa: E402
from app.experiment import ExperimentRun, data_manifest  # noqa: E402
from app.interception import pitch_grid  # noqa: E402
from app.pose_playback import provider_joints  # noqa: E402
from app.readiness import READINESS_VERSION, readiness  # noqa: E402
from app.spatial_intelligence import (  # noqa: E402
    MODEL_NAMES,
    SPATIAL_VERSION,
    SpatialParams,
    SpatialPlayer,
    compare_targets,
)
from app.visual_access import head_estimate  # noqa: E402

EXPERIMENT_ID = "exp_20261207_pad_pc_reachability_v01"
HORIZONS_MS = (300, 500, 1000, 1500, 2000)
SEED = 20261207
CELL_M = 2.0
LOCAL_RADIUS_M = 24.0
BLOCK_MS = 30_000
COVERAGE = 0.90
MIN_FACING_CONFIDENCE = SpatialParams().min_facing_confidence

ANCHOR_SQL = """
WITH unique_engagements AS (
    SELECT w.match_id, w.period, w.player_id, w.team_id, w.anchor_timestamp_ms AS ts,
           TRY_CAST(json_extract_string(e.raw_json, '$.player_in_possession_id') AS BIGINT) AS carrier_id
    FROM event_window w
    JOIN dynamic_events e USING (match_id, period, event_id)
    WHERE w.match_id IN (SELECT UNNEST(?)) AND w.selection_rule = 'engagement_start_m3p3'
    QUALIFY row_number() OVER (
        PARTITION BY w.match_id, w.period, w.player_id, w.anchor_timestamp_ms ORDER BY w.event_id
    ) = 1
)
SELECT a.*, d.x_m AS x, d.y_m AS y, d.vx_mps AS vx, d.vy_mps AS vy,
       (d.vx_mps - prev.vx_mps) / 0.4 AS ax, (d.vy_mps - prev.vy_mps) / 0.4 AS ay,
       c.x_m AS cx, c.y_m AS cy, cp.team_id AS carrier_team_id,
       CASE json_extract_string(TRY_CAST(m.home_team_side AS JSON), '$[' || CAST(a.period - 1 AS VARCHAR) || ']')
           WHEN 'left_to_right' THEN CASE WHEN t.side = 'home' THEN -1 ELSE 1 END
           WHEN 'right_to_left' THEN CASE WHEN t.side = 'home' THEN 1 ELSE -1 END
       END AS goalward_sign
FROM unique_engagements a
JOIN player_kinematics_10hz d ON d.match_id = a.match_id AND d.period = a.period AND d.player_id = a.player_id
    AND d.timestamp_ms = a.ts AND d.is_detected AND d.velocity_window_detected
JOIN player_kinematics_10hz prev ON prev.match_id = a.match_id AND prev.period = a.period
    AND prev.player_id = a.player_id AND prev.timestamp_ms = a.ts - 400 AND prev.velocity_window_detected
JOIN players cp ON cp.match_id = a.match_id AND cp.player_id = a.carrier_id AND cp.team_id <> a.team_id
JOIN player_kinematics_10hz c ON c.match_id = a.match_id AND c.period = a.period AND c.player_id = a.carrier_id
    AND c.timestamp_ms = a.ts AND c.is_detected
JOIN teams t ON t.match_id = a.match_id AND t.team_id = a.team_id
JOIN matches m ON m.match_id = a.match_id
WHERE isfinite(d.x_m) AND isfinite(d.y_m) AND isfinite(c.x_m) AND isfinite(c.y_m)
    AND isfinite(d.vx_mps) AND isfinite(d.vy_mps) AND isfinite(prev.vx_mps) AND isfinite(prev.vy_mps)
"""

POSE_SQL = """
SELECT a.match_id, a.period, a.player_id, a.ts, p.joints_json
FROM pad_pc_anchors a
JOIN pose_skeletons p ON p.match_id = a.match_id AND p.period = a.period AND p.player_id = a.player_id
    AND p.timestamp_ms BETWEEN a.ts - 39 AND a.ts
QUALIFY row_number() OVER (
    PARTITION BY a.match_id, a.period, a.player_id, a.ts ORDER BY p.timestamp_ms DESC, p.pose_frame DESC
) = 1
"""

OUTCOME_SQL = """
SELECT a.match_id, a.period, a.player_id, a.ts, d.timestamp_ms - a.ts AS horizon_ms,
       d.x_m AS end_x, d.y_m AS end_y, c.x_m AS end_cx, c.y_m AS end_cy
FROM pad_pc_anchors a
CROSS JOIN UNNEST(?) h(ms)
JOIN player_kinematics_10hz d ON d.match_id = a.match_id AND d.period = a.period AND d.player_id = a.player_id
    AND d.timestamp_ms = a.ts + h.ms AND d.is_detected AND isfinite(d.x_m) AND isfinite(d.y_m)
LEFT JOIN player_kinematics_10hz c ON c.match_id = a.match_id AND c.period = a.period AND c.player_id = a.carrier_id
    AND c.timestamp_ms = d.timestamp_ms AND c.is_detected AND isfinite(c.x_m) AND isfinite(c.y_m)
ORDER BY a.match_id, a.period, a.ts, a.player_id, d.timestamp_ms
"""

OCCLUSION_SQL = """
SELECT a.match_id, a.period, a.player_id, a.ts, t.player_id AS blocker_id, p.team_id, t.x, t.y
FROM pad_pc_anchors a
JOIN tracking_players t ON t.match_id = a.match_id AND t.period = a.period AND t.timestamp_ms = a.ts
JOIN players p ON p.match_id = t.match_id AND p.player_id = t.player_id
WHERE t.is_detected AND isfinite(t.x) AND isfinite(t.y)
    AND t.player_id NOT IN (a.player_id, a.carrier_id)
ORDER BY a.match_id, a.period, a.ts, a.player_id, t.player_id
"""


@dataclass(frozen=True)
class ArrivalRow:
    """Paired model arrival times at the endpoint and the area grid, in seconds."""

    match_id: int
    block: str
    outcome: np.ndarray
    grid: np.ndarray


def _records(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """Return one dictionary per query row, keyed by its selected columns."""
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _key(row: dict[str, Any]) -> tuple[int, int, int, int]:
    """Identify a defender's decision-time sample on the provider clock."""
    return row["match_id"], row["period"], row["player_id"], row["ts"]


def _block(row: dict[str, Any]) -> str:
    """Assign the sample to a period-scoped dependence block."""
    return f"{row['period']}:{row['ts'] // BLOCK_MS}"


def arrival_threshold(arrivals: np.ndarray) -> float | None:
    """Use a finite threshold only if the training coverage target can be attained."""
    if not len(arrivals):
        return None
    ordered = np.sort(np.where(np.isfinite(arrivals), arrivals, np.inf))
    threshold = ordered[math.ceil(COVERAGE * len(ordered)) - 1]
    return float(threshold) if math.isfinite(threshold) else None


def _coverage_area(rows: list[ArrivalRow], model: int, threshold: float) -> tuple[np.ndarray, np.ndarray]:
    """Return endpoint hits and grid area at a fixed arrival threshold."""
    hits = np.array([row.outcome[model] <= threshold for row in rows], dtype=float)
    areas = np.array([(row.grid[model] <= threshold).sum() * CELL_M**2 for row in rows], dtype=float)
    return hits, areas


def compare_fold(
    train: list[ArrivalRow],
    test: list[ArrivalRow],
    horizon_s: float,
) -> dict[str, Any]:
    """Measure raw-horizon performance and train-calibrated paired area and coverage."""
    result: dict[str, Any] = {"n_test": len(test), "n_train": len(train), "models": {}}
    if not train or not test:
        return {**result, "status": "unavailable"}
    blocks = [row.block for row in test]
    area, hits = {}, {}
    for i, name in enumerate(MODEL_NAMES):
        raw_hits, raw_area = _coverage_area(test, i, horizon_s)
        threshold = arrival_threshold(np.array([row.outcome[i] for row in train]))
        metrics = {
            "raw_coverage": float(raw_hits.mean()),
            "raw_mean_area_m2": float(raw_area.mean()),
            "calibrated_threshold_s": threshold,
            "calibrated_coverage": None,
            "calibrated_mean_area_m2": None,
        }
        if threshold is not None:
            hits[name], area[name] = _coverage_area(test, i, threshold)
            metrics.update(
                calibrated_coverage=float(hits[name].mean()), calibrated_mean_area_m2=float(area[name].mean())
            )
        result["models"][name] = metrics
    if "pose" in area and "tracking" in area:
        result["pose_minus_tracking_coverage"] = paired_block_bootstrap_diff(
            hits["pose"], hits["tracking"], blocks, seed=SEED
        )
        result["pose_minus_tracking_area_m2"] = paired_block_bootstrap_diff(
            area["pose"], area["tracking"], blocks, seed=SEED
        )
        result["protocol_criterion_met"] = bool(
            abs(result["pose_minus_tracking_coverage"][0]) <= 0.05 and result["pose_minus_tracking_area_m2"][2] < 0
        )
    return {**result, "status": "evaluated"}


def _access_row(
    anchor: dict[str, Any],
    outcome: dict[str, Any],
    joints: dict | None,
    blockers: list[VisualPlayer],
) -> dict[str, Any] | None:
    """Join decision-time carrier access to independently observed containment."""
    head = head_estimate(joints)
    if head is None or any(outcome[name] is None for name in ("end_cx", "end_cy")) or anchor["goalward_sign"] is None:
        return None
    origin = anchor["x"], anchor["y"]
    target = anchor["cx"], anchor["cy"]
    separation = math.dist(origin, target)
    if separation <= 0:
        return None
    speed = math.hypot(anchor["vx"], anchor["vy"])
    approach = ((target[0] - origin[0]) * anchor["vx"] + (target[1] - origin[1]) * anchor["vy"]) / separation
    observer = VisualPlayer(anchor["player_id"], anchor["team_id"], origin, head=head, speed_mps=speed)
    carrier = VisualPlayer(anchor["carrier_id"], anchor["carrier_team_id"], target)
    access = visual_intelligence(observer, [carrier, *blockers], [])["targets"][0]["p_visible"]
    if access is None:
        return None
    retained = math.hypot(outcome["end_x"] - outcome["end_cx"], outcome["end_y"] - outcome["end_cy"]) <= 3.0
    progress = anchor["goalward_sign"] * (outcome["end_cx"] - anchor["cx"])
    return {
        "xy": (separation, speed, approach),
        "access": access,
        "label": retained and progress <= 1.0,
        "block": _block(anchor),
        "match_id": anchor["match_id"],
    }


def _fit_visual(train: list[dict], test: list[dict]) -> dict[str, Any]:
    """Evaluate the incremental held-out association of geometric access."""
    y = np.array([row["label"] for row in test], dtype=float)
    y_fit = np.array([row["label"] for row in train], dtype=float)
    base = {"n_train": len(train), "n_test": len(test), "positive_test": int(y.sum())}
    if len(np.unique(y_fit)) < 2 or len(np.unique(y)) < 2:
        return {**base, "status": "unavailable"}

    def matrix(rows: list[dict]) -> np.ndarray:
        """Append visual access after the three baseline tracking features."""
        return np.array([(*row["xy"], row["access"]) for row in rows])

    train_x, test_x = matrix(train), matrix(test)
    probabilities = {
        model: fit_logistic(train_x[:, :cols], y_fit, l2=10.0).predict(test_x[:, :cols])
        for model, cols in (("xy", 3), ("xy_plus_visual", 4))
    }
    losses = {name: -np.log(np.clip(np.where(y, p, 1 - p), 1e-12, 1)) for name, p in probabilities.items()}
    return {
        **base,
        "status": "evaluated",
        "models": {
            name: {"log_loss": log_loss(y, p), "brier": brier(y, p), "roc_auc": auc(y, p)}
            for name, p in probabilities.items()
        },
        "visual_minus_tracking_log_loss": paired_block_bootstrap_diff(
            losses["xy_plus_visual"], losses["xy"], [row["block"] for row in test], seed=SEED
        ),
    }


def evaluate(con: duckdb.DuckDBPyConnection, match_ids: list[int]) -> dict[str, Any]:
    """Compute real observed endpoints with period-keyed joins and aggregate the study."""
    started = perf_counter()
    con.execute("CREATE TEMP TABLE pad_pc_anchors AS " + ANCHOR_SQL, [match_ids])
    anchors = _records(con.execute("SELECT * FROM pad_pc_anchors ORDER BY match_id, period, ts, player_id"))
    poses = {_key(row): provider_joints(row["joints_json"]) for row in _records(con.execute(POSE_SQL))}
    outcomes = defaultdict(dict)
    for row in _records(con.execute(OUTCOME_SQL, [list(HORIZONS_MS)])):
        outcomes[_key(row)][row["horizon_ms"]] = row
    blockers = defaultdict(list)
    for row in _records(con.execute(OCCLUSION_SQL)):
        blockers[_key(row)].append(VisualPlayer(row["blocker_id"], row["team_id"], (row["x"], row["y"])))
    grids = {
        mid: pitch_grid(length, width, CELL_M)[0]
        for mid, length, width in con.execute(
            "SELECT match_id, pitch_length, pitch_width FROM matches WHERE match_id IN (SELECT UNNEST(?))",
            [match_ids],
        ).fetchall()
    }
    query_seconds = perf_counter() - started
    coverage = defaultdict(
        lambda: {
            "causal_tracking_and_carrier": 0,
            "source_pose": 0,
            "usable_facing": 0,
            "outcome_tracking": defaultdict(int),
            "pose_paired": defaultdict(int),
            "dri_conditioned": defaultdict(int),
        }
    )
    arrivals = defaultdict(list)
    visual_rows = []
    prediction_started = perf_counter()
    for anchor in anchors:
        key = _key(anchor)
        mid, _, pid, _ = key
        counts = coverage[mid]
        counts["causal_tracking_and_carrier"] += 1
        observed = outcomes[key]
        for h_ms in observed:
            counts["outcome_tracking"][h_ms] += 1
        joints = poses.get(key)
        if not joints:
            continue
        counts["source_pose"] += 1
        if 1000 in observed:
            access = _access_row(anchor, observed[1000], joints, blockers[key])
            if access is not None:
                visual_rows.append(access)
        profile = posture(joints)
        facing = profile["facing"]
        if facing["facing_deg"] is None or (facing["orientation_confidence"] or 0) < MIN_FACING_CONFIDENCE:
            continue
        counts["usable_facing"] += 1
        origin = anchor["x"], anchor["y"]
        grid = grids[mid]
        nearby = grid[np.all(np.abs(grid - origin) <= LOCAL_RADIUS_M, axis=1)]
        for h_ms, end in observed.items():
            horizon_s = h_ms / 1000
            scores = readiness(profile, horizon_s=horizon_s)["directional_scores"]
            player = SpatialPlayer(
                pid,
                anchor["team_id"],
                origin,
                (anchor["vx"], anchor["vy"]),
                (anchor["ax"], anchor["ay"]),
                facing["facing_deg"],
                facing["orientation_confidence"],
                scores,
            )
            targets = np.vstack(((end["end_x"], end["end_y"]), nearby))
            prediction = compare_targets(
                [player], targets, horizon_s, selected_player_id=pid, include_players=False, include_sensitivity=False
            )
            individual = prediction["individual"]
            if individual is None:
                continue
            times = np.array([individual[f"{name}_arrival_s"] for name in MODEL_NAMES], dtype=float)
            times = np.where(np.isfinite(times), times, np.inf)
            arrivals[h_ms].append(ArrivalRow(mid, _block(anchor), times[:, 0], times[:, 1:]))
            counts["pose_paired"][h_ms] += 1
            counts["dri_conditioned"][h_ms] += int(pid in prediction["quality"]["posture_conditioned_player_ids"])
    fitted_seconds = perf_counter() - prediction_started
    estimates_started = perf_counter()
    folds = []
    for mid in match_ids:
        horizons = {
            str(h_ms): compare_fold(
                [row for row in arrivals[h_ms] if row.match_id != mid],
                [row for row in arrivals[h_ms] if row.match_id == mid],
                h_ms / 1000,
            )
            for h_ms in HORIZONS_MS
        }
        visual = _fit_visual(
            [row for row in visual_rows if row["match_id"] != mid],
            [row for row in visual_rows if row["match_id"] == mid],
        )
        folds.append({"held_out_match": mid, "horizons": horizons, "visual_containment_1s": visual})
    return {
        "experiment_id": EXPERIMENT_ID,
        "research_status": "exploratory",
        "coverage": dict(coverage),
        "folds": folds,
        "latency_s": {
            "queries": query_seconds,
            "prediction": fitted_seconds,
            "estimation": perf_counter() - estimates_started,
        },
    }


def main(argv: list[str] | None = None) -> int:
    """Run on a clean revision and preserve the original experiment artifacts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(SETTINGS["database_path"]))
    parser.add_argument("--output", type=Path, default=ROOT / "experiments" / EXPERIMENT_ID)
    args = parser.parse_args(argv)
    if (args.output / "run.json").exists():
        parser.error("run already recorded in the output directory")
    state = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True, check=True
    )
    if state.stdout.strip():
        parser.error("a clean source revision is required")
    match_ids = [int(mid) for mid in SETTINGS["matches"]]
    params = {
        "spatial_version": SPATIAL_VERSION,
        "vision_version": DEFENSIVE_VISION_VERSION,
        "readiness_version": READINESS_VERSION,
        "horizons_ms": HORIZONS_MS,
        "cell_m": CELL_M,
        "local_radius_m": LOCAL_RADIUS_M,
        "block_ms": BLOCK_MS,
        "target_coverage": COVERAGE,
        "spatial_params": asdict(SpatialParams()),
        "visual_l2": 10.0,
    }
    with duckdb.connect(str(args.database.resolve()), read_only=True) as con:
        manifest = data_manifest(con, match_ids)
        verified = {
            f["match_id"]
            for f in manifest["files"]
            if f["role"] == "bodypose" and f["sha256"] and f["verified_against"] == "upstream_manifest"
        }
        if verified != set(match_ids):
            parser.error(
                f"verified full pose archives are required for every configured match, found {sorted(verified)}"
            )
        with ExperimentRun(EXPERIMENT_ID, params, seed=SEED, folder=args.output) as run:
            run.record_inputs(con, match_ids)
            run.metrics = evaluate(con, match_ids)
    for fold in run.metrics["folds"]:
        print(f"held_out={fold['held_out_match']} {fold['horizons']['1000']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
