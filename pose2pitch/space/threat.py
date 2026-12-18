"""Expected-threat (xT) pitch surface and who controls it now (threat_surface_v1, pitch_control_v1).

The surface uses only SkillCorner's own `xthreat` model output in Dynamic Events. Every `passing_option`
is placed where its player stood at `peak_passing_option_frame`, the frame SkillCorner anchors the value
to, and turned to a left-to-right attack. A cell holds the Gaussian-weighted mean of the options around
it, pooled over both matches and mirrored across the long axis. It describes the options that occurred
in two matches. It is not a trained xT model and no published value grid is used.

Pitch control reuses `interception_v1`: arrival times of every tracked player, the team in possession
limited by the ball's own travel time. Both layers are EXPERIMENTAL.
"""

from __future__ import annotations

import math
from typing import NamedTuple, Sequence, TypedDict

import duckdb
import numpy as np
from numpy.typing import NDArray

from pose2pitch.space.interception import INTERCEPTION_VERSION, BallParams
from pose2pitch.space.kinematics import KINEMATICS_VERSION
from pose2pitch.space.pitch_geometry import attack_sign, team_attacking_side
from pose2pitch.space.reachability import REACH_XY_VERSION, MotionParams, arrival_time_xy_pairs
from pose2pitch.data.services import _home_team_side, period_clocks
from pose2pitch.data.sync import clock_windows, to_clock

THREAT_SURFACE_VERSION = "threat_surface_v1"
PITCH_CONTROL_VERSION = "pitch_control_v1"
COLUMNS, ROWS = 21, 14
LENGTH_M, WIDTH_M = 105.0, 68.0
BANDWIDTH_M = 4.0
MIN_LOCAL_SAMPLES = 4.0
CONTROL_HORIZON_S = 6.0
CONTROL_SCAN_STEP_S = 0.1


class ThreatPoint(NamedTuple):
    """One passing option in attack-normalised metres with SkillCorner's threat value."""

    x: float
    y: float
    threat: float


class ThreatCell(NamedTuple):
    """Smoothed threat of one cell, or `None` with too few nearby options, and its local sample size."""

    value: float | None
    samples: float


class ControlFrame(TypedDict):
    """Control of one tracking sample. `control` is the percentage for the team in possession, row by row."""

    clock_ms: int
    attacking_side: str | None
    attack_sign: int | None
    control: list[int] | None
    reachable: list[bool] | None


def cell_centres(length_m: float = LENGTH_M, width_m: float = WIDTH_M) -> NDArray[np.float64]:
    """Centres of the fixed 21 x 14 grid, scaled to the pitch, from the lowest y and x upwards."""
    xs: NDArray[np.float64] = (np.arange(COLUMNS) + 0.5) * length_m / COLUMNS - length_m / 2
    ys: NDArray[np.float64] = (np.arange(ROWS) + 0.5) * width_m / ROWS - width_m / 2
    grid_x, grid_y = np.meshgrid(xs, ys)
    return np.column_stack([grid_x.ravel(), grid_y.ravel()])


def threat_surface(
    points: Sequence[ThreatPoint], bandwidth_m: float = BANDWIDTH_M, min_samples: float = MIN_LOCAL_SAMPLES
) -> list[ThreatCell]:
    """Kernel-weighted mean threat per cell.

    Args:
        points: options with attack-normalised coordinates. Each counts once on each side of the long axis.
        bandwidth_m: standard deviation of the Gaussian kernel.
        min_samples: smallest sum of kernel weights that supports a value.

    Returns:
        One cell per grid centre, in `cell_centres` order.
    """
    usable: list[ThreatPoint] = [p for p in points if all(math.isfinite(v) for v in p)]
    if not usable:
        return [ThreatCell(value=None, samples=0.0)] * (COLUMNS * ROWS)
    data: NDArray[np.float64] = np.asarray(usable, dtype=float)
    centres: NDArray[np.float64] = cell_centres()
    weights: NDArray[np.float64] = np.zeros((len(centres), len(data)))
    for side in (1.0, -1.0):
        squared: NDArray[np.float64] = (centres[:, :1] - data[:, 0]) ** 2 + (centres[:, 1:] - side * data[:, 1]) ** 2
        # Both halves share each option, so the sample size still counts every option once.
        weights += 0.5 * np.exp(-squared / (2 * bandwidth_m**2))
    totals: NDArray[np.float64] = weights.sum(axis=1)
    sums: NDArray[np.float64] = weights @ data[:, 2]
    return [
        ThreatCell(value=float(value / total) if total >= min_samples else None, samples=float(total))
        for value, total in zip(sums, totals, strict=True)
    ]


def control_percent(
    attackers: NDArray[np.float64],
    defenders: NDArray[np.float64],
    ball: tuple[float, float],
    centres: NDArray[np.float64],
    motion: MotionParams,
    ball_params: BallParams,
) -> NDArray[np.float64]:
    """Keep the original percentage API for experiment and model callers."""
    return control_grid(attackers, defenders, ball, centres, motion, ball_params)[0]


def control_grid(
    attackers: NDArray[np.float64],
    defenders: NDArray[np.float64],
    ball: tuple[float, float],
    centres: NDArray[np.float64],
    motion: MotionParams,
    ball_params: BallParams,
) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    """Chance, in percent, that the team in possession controls each cell first (`interception_v1` logistic).

    Args:
        attackers: rows of x, y, vx, vy for the team in possession.
        defenders: rows of x, y, vx, vy for the other team.
        ball: ball position in metres.
        centres: cell centres in metres.
        motion: reachability parameters.
        ball_params: ball speed and logistic temperature.

    Returns:
        Percentages and a reachability mask. Cells neither side reaches retain the model fallback of 50.
    """
    team: NDArray[np.float64] = np.vstack([attackers, defenders])
    players, cells = len(team), len(centres)
    states: NDArray[np.float64] = np.repeat(team, cells, axis=0)
    times: NDArray[np.float64] = arrival_time_xy_pairs(
        states[:, 0],
        states[:, 1],
        states[:, 2],
        states[:, 3],
        np.tile(centres[:, 0], players),
        np.tile(centres[:, 1], players),
        motion,
        max_time_s=CONTROL_HORIZON_S,
        step_s=CONTROL_SCAN_STEP_S,
    ).reshape(players, cells)
    flight: NDArray[np.float64] = np.hypot(centres[:, 0] - ball[0], centres[:, 1] - ball[1]) / ball_params.speed_mps
    attack: NDArray[np.float64] = np.maximum(times[: len(attackers)].min(axis=0), flight + ball_params.release_delay_s)
    defence: NDArray[np.float64] = times[len(attackers) :].min(axis=0)
    both_late: NDArray[np.bool_] = np.isinf(attack) & np.isinf(defence)
    with np.errstate(invalid="ignore"):
        margin: NDArray[np.float64] = np.where(both_late, 0.0, defence - attack)
    return 100.0 / (1.0 + np.exp(-np.clip(margin / ball_params.temperature_s, -60.0, 60.0))), ~both_late


def load_threat_points(con: duckdb.DuckDBPyConnection, match_id: int | None = None) -> list[ThreatPoint]:
    """Every passing option with a threat value and a tracked player at its SkillCorner anchor frame.

    Args:
        con: processed store.
        match_id: one match only, or `None` for every match (the surface on the match page).
    """
    rows: list[tuple[float, float, float, str]] = con.execute(
        """WITH options AS (
             SELECT match_id, player_id, attacking_side,
                    TRY_CAST(json_extract_string(raw_json, '$.xthreat') AS DOUBLE) AS threat,
                    TRY_CAST(json_extract_string(raw_json, '$.peak_passing_option_frame') AS BIGINT) AS frame
             FROM dynamic_events WHERE event_type = 'passing_option' AND (? IS NULL OR match_id = ?))
           SELECT t.x, t.y, o.threat, o.attacking_side
           FROM options o JOIN tracking_players t
             ON t.match_id = o.match_id AND t.player_id = o.player_id AND t.frame = o.frame
           WHERE o.threat IS NOT NULL AND t.x IS NOT NULL AND t.y IS NOT NULL
           ORDER BY o.match_id, o.frame, o.player_id""",
        [match_id, match_id],
    ).fetchall()
    points: list[ThreatPoint] = []
    for x, y, threat, side in rows:
        sign: int | None = attack_sign(side)
        if sign is not None:
            points.append(ThreatPoint(x=sign * x, y=sign * y, threat=threat))
    return points


def threat_document(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    """The threat surface with its grid, sample size and limitations."""
    points: list[ThreatPoint] = load_threat_points(con)
    cells: list[ThreatCell] = threat_surface(points)
    values: list[float] = [cell.value for cell in cells if cell.value is not None]
    return {
        "metric_version": THREAT_SURFACE_VERSION,
        "lineage": "DERIVED from SOURCE xthreat",
        "status": "available" if values else "unavailable",
        "columns": COLUMNS,
        "rows": ROWS,
        "attack": "left_to_right",
        "bandwidth_m": BANDWIDTH_M,
        "options": len(points),
        "maximum": max(values) if values else None,
        "cells": [None if cell.value is None else round(cell.value, 5) for cell in cells],
        "samples": [round(cell.samples, 1) for cell in cells],
        "limitations": [
            "Mean of SkillCorner xthreat over the passing options of two matches, smoothed over 4 m.",
            "Options that nobody offered are not represented, so it is not a full xT model.",
        ],
    }


def control_window(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    start_clock_ms: int,
    duration_ms: int,
    step_ms: int,
    motion: MotionParams,
    ball_params: BallParams,
) -> dict[str, object]:
    """Pitch control on the playback clock, one grid per step, without filling gaps.

    Args:
        con: processed store.
        match_id: SkillCorner match id.
        start_clock_ms: first playback-clock millisecond.
        duration_ms: length of the window.
        step_ms: spacing between samples, a multiple of the 100 ms tracking step.
        motion: reachability parameters.
        ball_params: ball model parameters.

    Returns:
        Grid size, versions and one `ControlFrame` per tracked sample.
    """
    clocks = period_clocks(con, match_id)
    size: tuple[float, float] | None = con.execute(
        "SELECT pitch_length, pitch_width FROM matches WHERE match_id = ?", [match_id]
    ).fetchone()
    length, width = (size[0] or LENGTH_M, size[1] or WIDTH_M) if size else (LENGTH_M, WIDTH_M)
    centres: NDArray[np.float64] = cell_centres(length_m=length, width_m=width)
    home_sides: list[str] | None = _home_team_side(con, match_id)
    frames: list[ControlFrame] = []
    for period, start, end in clock_windows(start_clock_ms, start_clock_ms + duration_ms, clocks):
        balls: list[tuple[int, float | None, float | None, str | None]] = con.execute(
            """SELECT timestamp_ms, x, y, possession_group FROM tracking_ball
               WHERE match_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ? AND timestamp_ms % ? = 0
               ORDER BY timestamp_ms""",
            [match_id, period, start, end, step_ms],
        ).fetchall()
        moving: dict[tuple[int, str], list[tuple[float, float, float, float]]] = {}
        for timestamp, side, x, y, vx, vy in con.execute(
            """SELECT k.timestamp_ms, t.side, k.x_m, k.y_m, k.vx_mps, k.vy_mps
               FROM player_kinematics_10hz k
               JOIN players p ON p.match_id = k.match_id AND p.player_id = k.player_id
               JOIN teams t ON t.match_id = p.match_id AND t.team_id = p.team_id
               WHERE k.match_id = ? AND k.period = ? AND k.timestamp_ms BETWEEN ? AND ?
                 AND k.timestamp_ms % ? = 0 AND k.vx_mps IS NOT NULL AND k.x_m IS NOT NULL
               ORDER BY k.timestamp_ms, k.player_id""",
            [match_id, period, start, end, step_ms],
        ).fetchall():
            moving.setdefault((timestamp, side), []).append((x, y, vx, vy))
        for timestamp, ball_x, ball_y, group in balls:
            side: str | None = {"home team": "home", "away team": "away"}.get(group or "")
            sign: int | None = attack_sign(team_attacking_side(side, period, home_sides)) if side else None
            own = moving.get((timestamp, side or ""))
            other = moving.get((timestamp, "away" if side == "home" else "home"))
            known: bool = sign is not None and bool(own) and bool(other) and ball_x is not None and ball_y is not None
            percent: list[int] | None = None
            reachable = None
            if known and ball_x is not None and ball_y is not None:
                scores, mask = control_grid(
                    attackers=np.asarray(own, dtype=float),
                    defenders=np.asarray(other, dtype=float),
                    ball=(ball_x, ball_y),
                    centres=centres,
                    motion=motion,
                    ball_params=ball_params,
                )
                percent = np.rint(scores).astype(int).tolist()
                reachable = mask.tolist()
            clock: int | None = to_clock(period, timestamp, clocks)
            if clock is not None:
                frames.append(
                    ControlFrame(
                        clock_ms=clock, attacking_side=side, attack_sign=sign, control=percent, reachable=reachable
                    )
                )
    return {
        "metric_version": PITCH_CONTROL_VERSION,
        "model_versions": {
            "arrival": REACH_XY_VERSION,
            "interception": INTERCEPTION_VERSION,
            "kinematics": KINEMATICS_VERSION,
        },
        "lineage": "EXPERIMENTAL",
        "match_id": match_id,
        "columns": COLUMNS,
        "rows": ROWS,
        "step_ms": step_ms,
        "frames": frames,
    }
