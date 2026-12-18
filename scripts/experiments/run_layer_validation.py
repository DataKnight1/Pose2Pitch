"""Check pitch_control_v1 against pass outcomes and threat_surface_v1 across matches and against shots.

Pre-registration: experiments/exp_20261213_layer_validation_v02/README.md. The command
refuses a dirty worktree and an existing run record.
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT: Path = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402
from numpy.typing import NDArray  # noqa: E402

from app.analytics_api import BALL, MOTION  # noqa: E402
from app.config import SETTINGS  # noqa: E402
from app.evaluation import auc, block_bootstrap_ci  # noqa: E402
from app.experiment import ExperimentRun  # noqa: E402
from app.pitch_geometry import attack_sign  # noqa: E402
from app.services import period_clocks  # noqa: E402
from app.sync import to_clock  # noqa: E402
from app.threat import (  # noqa: E402
    PITCH_CONTROL_VERSION,
    THREAT_SURFACE_VERSION,
    ThreatPoint,
    cell_centres,
    control_window,
    load_threat_points,
    threat_surface,
)

EXPERIMENT_ID: str = "exp_20261213_layer_validation_v02"
SEED: int = 20261213
BOOTSTRAP: int = 1000
BLOCK_MS: int = 60_000
LENGTH_M: float = 105.0
WIDTH_M: float = 68.0
Summary = dict[str, float | int | None]


class Pass(NamedTuple):
    """One pass from a `player_possession` row, in SkillCorner pitch metres."""

    match_id: int
    period: int
    timestamp_ms: int
    team_side: str
    completed: bool
    led_to_shot: bool
    target_x: float | None
    target_y: float | None
    reception_x: float | None
    reception_y: float | None
    attacking_side: str | None
    distance_m: float | None
    provider_completion: float | None
    provider_threat: float | None


def _float(value: object) -> float | None:
    """A finite float, or `None`."""
    if value is None:
        return None
    try:
        number: float = float(str(value))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _distance(start_x: object, start_y: object, end_x: object, end_y: object) -> float | None:
    """Metres from the release to the target; both come in the same attack frame, so the frame cancels."""
    points: list[float | None] = [_float(v) for v in (start_x, start_y, end_x, end_y)]
    if any(p is None for p in points):
        return None
    x0, y0, x1, y1 = (float(p or 0.0) for p in points)
    return math.hypot(x1 - x0, y1 - y0)


def load_passes(con: duckdb.DuckDBPyConnection, match_id: int) -> list[Pass]:
    """Completed and failed passes of one match (offside and missing outcomes excluded)."""
    rows: list[tuple[object, ...]] = con.execute(
        """SELECT de.period, de.end_timestamp_ms, t.side,
                  json_extract_string(de.raw_json, '$.pass_outcome'),
                  json_extract_string(de.raw_json, '$.lead_to_shot'),
                  json_extract_string(de.raw_json, '$.player_targeted_x_pass'),
                  json_extract_string(de.raw_json, '$.player_targeted_y_pass'),
                  json_extract_string(de.raw_json, '$.player_targeted_x_reception'),
                  json_extract_string(de.raw_json, '$.player_targeted_y_reception'),
                  de.attacking_side,
                  json_extract_string(de.raw_json, '$.x_end'),
                  json_extract_string(de.raw_json, '$.y_end'),
                  json_extract_string(de.raw_json, '$.player_targeted_xpass_completion'),
                  json_extract_string(de.raw_json, '$.player_targeted_xthreat')
           FROM dynamic_events de
           JOIN teams t ON t.match_id = de.match_id AND t.team_id = de.team_id
           WHERE de.match_id = ? AND de.event_type = 'player_possession'
             AND json_extract_string(de.raw_json, '$.end_type') = 'pass'
             AND json_extract_string(de.raw_json, '$.pass_outcome') IN ('successful', 'unsuccessful')
             AND de.end_timestamp_ms IS NOT NULL
           ORDER BY de.period, de.end_timestamp_ms""",
        [match_id],
    ).fetchall()
    passes: list[Pass] = []
    for row in rows:
        passes.append(
            Pass(
                match_id=match_id,
                period=int(str(row[0])),
                timestamp_ms=int(str(row[1])),
                team_side=str(row[2]),
                completed=row[3] == "successful",
                led_to_shot=str(row[4]).lower() == "true",
                target_x=_float(row[5]),
                target_y=_float(row[6]),
                reception_x=_float(row[7]),
                reception_y=_float(row[8]),
                attacking_side=None if row[9] is None else str(row[9]),
                distance_m=_distance(row[10], row[11], row[5], row[6]),
                provider_completion=_float(row[12]),
                provider_threat=_float(row[13]),
            )
        )
    return passes


def nearest_cell(centres: NDArray[np.float64], x: float, y: float) -> int:
    """Index of the grid cell whose centre is nearest, i.e. the cell that contains the point."""
    return int(np.argmin((centres[:, 0] - x) ** 2 + (centres[:, 1] - y) ** 2))


def auc_summary(labels: list[bool], scores: list[float], blocks: list[str]) -> Summary:
    """AUC with a block-bootstrap interval, and the counts behind it."""
    y: NDArray[np.float64] = np.asarray(labels, dtype=float)
    p: NDArray[np.float64] = np.asarray(scores, dtype=float)
    if len(y) == 0 or y.min() == y.max():
        return {"auc": None, "low": None, "high": None, "n": len(y), "positives": int(y.sum())}
    index: NDArray[np.float64] = np.arange(len(y), dtype=float)

    def statistic(rows: NDArray[np.float64]) -> float:
        """AUC of the resampled rows."""
        chosen: NDArray[np.int64] = rows.astype(np.int64)
        return auc(y[chosen], p[chosen])

    point, low, high = block_bootstrap_ci(index, blocks, statistic, n_boot=BOOTSTRAP, seed=SEED)
    return {
        "auc": round(point, 4),
        "low": None if math.isnan(low) else round(low, 4),
        "high": None if math.isnan(high) else round(high, 4),
        "n": len(y),
        "positives": int(y.sum()),
    }


def _block(item: Pass) -> str:
    """Bootstrap block: match, period and minute of the match clock."""
    return f"{item.match_id}:{item.period}:{item.timestamp_ms // BLOCK_MS}"


def possession_sides(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[tuple[int, int], str | None]:
    """Team in possession of the ball per (period, timestamp) sample."""
    groups: dict[str, str] = {"home team": "home", "away team": "away"}
    rows: list[tuple[int, int, str | None]] = con.execute(
        "SELECT period, timestamp_ms, possession_group FROM tracking_ball WHERE match_id = ?", [match_id]
    ).fetchall()
    return {(period, timestamp): groups.get(group or "") for period, timestamp, group in rows}


def control_check(con: duckdb.DuckDBPyConnection, match_id: int, passes: list[Pass]) -> dict[str, object]:
    """Q1: the passing team's control of the target cell at release, against the pass outcome."""
    clocks = period_clocks(con, match_id)
    centres: NDArray[np.float64] = cell_centres()
    holders: dict[tuple[int, int], str | None] = possession_sides(con, match_id)
    excluded: dict[str, int] = {
        "no_target": 0,
        "no_direction": 0,
        "off_pitch": 0,
        "no_grid": 0,
        "other_team_in_possession": 0,
    }
    labels: list[bool] = []
    control: list[float] = []
    distance: list[float] = []
    distance_labels: list[bool] = []
    distance_blocks: list[str] = []
    provider: list[float] = []
    provider_labels: list[bool] = []
    provider_blocks: list[str] = []
    blocks: list[str] = []
    for item in passes:
        if item.target_x is None or item.target_y is None:
            excluded["no_target"] += 1
            continue
        # Dynamic Events positions are given as if the team attacked left to right (erratum of v01).
        sign: int | None = attack_sign(item.attacking_side)
        if sign is None:
            excluded["no_direction"] += 1
            continue
        target_x: float = sign * item.target_x
        target_y: float = sign * item.target_y
        if abs(target_x) > LENGTH_M / 2 or abs(target_y) > WIDTH_M / 2:
            excluded["off_pitch"] += 1
            continue
        sample: int = (item.timestamp_ms // 100) * 100
        if holders.get((item.period, sample)) != item.team_side:
            excluded["other_team_in_possession"] += 1
            continue
        clock: int | None = to_clock(item.period, sample, clocks)
        window: dict[str, object] = (
            control_window(con, match_id, clock, 400, 100, MOTION, BALL) if clock is not None else {}
        )
        frames: object = window.get("frames")
        frame_list: list[dict[str, object]] = frames if isinstance(frames, list) else []
        grid: object = next((f.get("control") for f in frame_list if f.get("clock_ms") == clock), None)
        if not isinstance(grid, list):
            excluded["no_grid"] += 1
            continue
        labels.append(item.completed)
        control.append(float(grid[nearest_cell(centres, target_x, target_y)]))
        if item.distance_m is not None:
            distance.append(-item.distance_m)
            distance_labels.append(item.completed)
            distance_blocks.append(_block(item))
        blocks.append(_block(item))
        if item.provider_completion is not None:
            provider.append(item.provider_completion)
            provider_labels.append(item.completed)
            provider_blocks.append(_block(item))
    completed: list[float] = [value for value, ok in zip(control, labels, strict=True) if ok]
    failed: list[float] = [value for value, ok in zip(control, labels, strict=True) if not ok]
    return {
        "passes": len(passes),
        "eligible": len(labels),
        "excluded": excluded,
        "control_auc": auc_summary(labels, control, blocks),
        "distance_auc": auc_summary(distance_labels, distance, distance_blocks),
        "provider_xpass_completion_auc": auc_summary(provider_labels, provider, provider_blocks),
        "mean_control_completed": round(float(np.mean(completed)), 2) if completed else None,
        "mean_control_failed": round(float(np.mean(failed)), 2) if failed else None,
    }


def _ranks(values: NDArray[np.float64]) -> NDArray[np.float64]:
    """Ranks starting at 1, ties averaged."""
    order: NDArray[np.int64] = np.argsort(values, kind="mergesort")
    ranks: NDArray[np.float64] = np.empty(len(values))
    ranks[order] = np.arange(1, len(values) + 1)
    for value in np.unique(values):
        tied: NDArray[np.bool_] = values == value
        if tied.sum() > 1:
            ranks[tied] = ranks[tied].mean()
    return ranks


def spearman(a: list[float | None], b: list[float | None]) -> tuple[float, int]:
    """Spearman correlation over the cells where both surfaces have a value, and that cell count."""
    pairs: list[tuple[float, float]] = [(x, y) for x, y in zip(a, b, strict=True) if x is not None and y is not None]
    if len(pairs) < 3:
        return math.nan, len(pairs)
    left: NDArray[np.float64] = _ranks(np.asarray([p[0] for p in pairs]))
    right: NDArray[np.float64] = _ranks(np.asarray([p[1] for p in pairs]))
    return float(np.corrcoef(left, right)[0, 1]), len(pairs)


def surface_values(points: list[ThreatPoint]) -> list[float | None]:
    """Cell values of a threat surface built from these options."""
    return [cell.value for cell in threat_surface(points)]


def reliability_check(points: dict[int, list[ThreatPoint]]) -> dict[str, object]:
    """Q2: rank agreement of the two single-match surfaces, with a bootstrap over options."""
    first, second = sorted(points)
    rho, cells = spearman(surface_values(points[first]), surface_values(points[second]))
    rng: np.random.Generator = np.random.default_rng(SEED)
    draws: list[float] = []
    for _ in range(BOOTSTRAP):
        resampled: list[list[ThreatPoint]] = []
        for match_id in (first, second):
            chosen: NDArray[np.int64] = rng.integers(0, len(points[match_id]), len(points[match_id]))
            resampled.append([points[match_id][i] for i in chosen])
        value, _ = spearman(surface_values(resampled[0]), surface_values(resampled[1]))
        if math.isfinite(value):
            draws.append(value)
    return {
        "spearman": round(rho, 4),
        "low": round(float(np.quantile(draws, 0.025)), 4) if draws else None,
        "high": round(float(np.quantile(draws, 0.975)), 4) if draws else None,
        "cells_compared": cells,
        "options": {str(match_id): len(points[match_id]) for match_id in (first, second)},
    }


def shot_check(points: dict[int, list[ThreatPoint]], passes: dict[int, list[Pass]]) -> list[dict[str, object]]:
    """Q3: held-out surface value at the reception cell against `lead_to_shot`, both directions."""
    centres: NDArray[np.float64] = cell_centres()
    results: list[dict[str, object]] = []
    for held_out in sorted(passes):
        trained: list[int] = [match_id for match_id in sorted(points) if match_id != held_out]
        surface: list[float | None] = surface_values([p for match_id in trained for p in points[match_id]])
        labels: list[bool] = []
        values: list[float] = []
        provider: list[float] = []
        provider_labels: list[bool] = []
        blocks: list[str] = []
        provider_blocks: list[str] = []
        excluded: dict[str, int] = {"no_reception": 0, "no_direction": 0, "empty_cell": 0}
        for item in passes[held_out]:
            if not item.completed:
                continue
            sign: int | None = attack_sign(item.attacking_side)
            if item.reception_x is None or item.reception_y is None:
                excluded["no_reception"] += 1
                continue
            if sign is None:
                excluded["no_direction"] += 1
                continue
            # Already in the left-to-right frame of the surface (erratum of v01).
            value: float | None = surface[nearest_cell(centres, item.reception_x, item.reception_y)]
            if value is None:
                excluded["empty_cell"] += 1
                continue
            labels.append(item.led_to_shot)
            values.append(value)
            blocks.append(_block(item))
            if item.provider_threat is not None:
                provider.append(item.provider_threat)
                provider_labels.append(item.led_to_shot)
                provider_blocks.append(_block(item))
        results.append(
            {
                "held_out_match": held_out,
                "surface_from": trained,
                "excluded": excluded,
                "surface_auc": auc_summary(labels, values, blocks),
                "provider_xthreat_auc": auc_summary(provider_labels, provider, provider_blocks),
            }
        )
    return results


def evaluate(con: duckdb.DuckDBPyConnection, match_ids: list[int]) -> dict[str, object]:
    """Every pre-registered check, with each match reported separately."""
    passes: dict[int, list[Pass]] = {match_id: load_passes(con, match_id) for match_id in match_ids}
    points: dict[int, list[ThreatPoint]] = {match_id: load_threat_points(con, match_id) for match_id in match_ids}
    control: dict[str, object] = {
        str(match_id): control_check(con, match_id, passes[match_id]) for match_id in match_ids
    }
    reliability: dict[str, object] = reliability_check(points)
    shots: list[dict[str, object]] = shot_check(points, passes)

    def above_half(summary: object) -> bool:
        """True when an AUC interval lies above 0.5."""
        return isinstance(summary, dict) and isinstance(summary.get("low"), float) and summary["low"] > 0.5

    criteria: dict[str, bool] = {
        "C1_control_auc_above_half_both_matches": all(
            above_half(result.get("control_auc")) for result in control.values() if isinstance(result, dict)
        ),
        "C2_surface_rank_agreement": isinstance(reliability["spearman"], float)
        and reliability["spearman"] >= 0.7
        and isinstance(reliability["low"], float)
        and reliability["low"] > 0.5,
        "C3_surface_shot_auc_above_half_both_directions": all(above_half(r["surface_auc"]) for r in shots),
    }
    return {"control": control, "threat_reliability": reliability, "threat_shots": shots, "criteria": criteria}


def main(argv: list[str] | None = None) -> int:
    """Run on a clean revision and write the experiment record."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(SETTINGS["database_path"]))
    parser.add_argument("--output", type=Path, default=ROOT / "experiments" / EXPERIMENT_ID)
    args: argparse.Namespace = parser.parse_args(argv)
    if (args.output / "run.json").exists():
        parser.error("run already recorded in the output directory")
    state: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
        capture_output=True,
        text=True,
        check=True,
    )
    if state.stdout.strip():
        parser.error("a clean source revision is required")
    match_ids: list[int] = [int(match_id) for match_id in SETTINGS["matches"]]
    params: dict[str, object] = {
        "pitch_control_version": PITCH_CONTROL_VERSION,
        "threat_surface_version": THREAT_SURFACE_VERSION,
        "bootstrap": BOOTSTRAP,
        "block_ms": BLOCK_MS,
        "control_step_ms": 100,
    }
    with duckdb.connect(str(args.database.resolve()), read_only=True) as con:
        with ExperimentRun(EXPERIMENT_ID, params, seed=SEED, folder=args.output) as run:
            run.record_inputs(con, match_ids)
            run.metrics = evaluate(con, match_ids)
    print(run.metrics["criteria"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
