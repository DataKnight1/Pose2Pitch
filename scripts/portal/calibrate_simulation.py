"""Derive aggregate parameters for the public simulation from the processed SkillCorner store.

    python scripts/portal/calibrate_simulation.py [--database PATH] [--out PATH]

The output (`scripts/portal/simulation_calibration.json`) holds only quantiles, means, shares and
rates pooled over the configured matches. It never holds an identifier, a name, a time stamp or a
per-frame value, and `assert_aggregate_only` refuses to write a document that looks as if it did.
The store is opened read-only with two threads and a 1 GB memory limit; every query aggregates
inside DuckDB, so no table is loaded into Python.

Units: metres, seconds, metres per second, degrees and centimetres. Tracking is 10 Hz, pose 25 Hz.
Positions are expressed in each team's attacking frame (+x towards the goal it attacks), derived
from the period-aware `home_team_side` of the match metadata.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import duckdb
import numpy as np

ROOT: Path = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE: Path = ROOT / "data" / "processed" / "defensive_twin.duckdb"
DEFAULT_OUT: Path = Path(__file__).resolve().with_name("simulation_calibration.json")
CALIBRATION_VERSION: str = "simulation_calibration_v1"

#: Recursive JSON value written to the calibration file.
JsonValue = float | int | str | bool | None | list["JsonValue"] | dict[str, "JsonValue"]

#: Quantile levels reported for every distribution.
LEVELS: tuple[float, ...] = (0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99)
#: Speed thresholds (m/s) for high-intensity running and sprinting.
HIGH_INTENSITY_MPS: float = 5.5
SPRINT_MPS: float = 7.0
#: Every n-th pose observation is parsed for joint uncertainty and segment lengths.
POSE_STRIDE: int = 97
#: Speed bins (m/s) for posture against speed.
SPEED_BINS: tuple[float, ...] = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 12.0)
JOINTS: tuple[str, ...] = (
    "midHip",
    "neck",
    "nose",
    "lHip",
    "rHip",
    "lKnee",
    "rKnee",
    "lAnkle",
    "rAnkle",
    "lHeel",
    "rHeel",
    "lBigToe",
    "rBigToe",
    "lShoulder",
    "rShoulder",
    "lElbow",
    "rElbow",
    "lWrist",
    "rWrist",
    "lEar",
    "rEar",
)
#: Body segments measured as 3D distances between two joints (averaged over both sides).
SEGMENTS: dict[str, tuple[tuple[str, str], ...]] = {
    "thigh_m": (("lHip", "lKnee"), ("rHip", "rKnee")),
    "shin_m": (("lKnee", "lAnkle"), ("rKnee", "rAnkle")),
    "upper_arm_m": (("lShoulder", "lElbow"), ("rShoulder", "rElbow")),
    "forearm_m": (("lElbow", "lWrist"), ("rElbow", "rWrist")),
    "foot_m": (("lHeel", "lBigToe"), ("rHeel", "rBigToe")),
    "shoulder_width_m": (("lShoulder", "rShoulder"),),
    "hip_width_m": (("lHip", "rHip"),),
    "trunk_m": (("midHip", "neck"),),
    "head_m": (("neck", "nose"),),
    "ear_width_m": (("lEar", "rEar"),),
}
#: Position names grouped into the movement groups of the simulation.
GROUP_OF_POSITION: dict[str, str] = {
    "Goalkeeper": "goalkeeper",
    "Left Center Back": "central_defender",
    "Right Center Back": "central_defender",
    "Center Back": "central_defender",
    "Left Back": "full_back",
    "Right Back": "full_back",
    "Left Defensive Midfield": "midfielder",
    "Right Defensive Midfield": "midfielder",
    "Defensive Midfield": "midfielder",
    "Left Midfield": "midfielder",
    "Right Midfield": "midfielder",
    "Central Midfield": "midfielder",
    "Attacking Midfield": "midfielder",
    "Left Winger": "wide_attacker",
    "Right Winger": "wide_attacker",
    "Center Forward": "center_forward",
}
#: Tokens that must never appear in a key of the calibration document.
FORBIDDEN_KEY: re.Pattern[str] = re.compile(
    r"(?:^|_)(?:id|ids|uuid|name|names|surname|birthday|timestamp|timestamps|time_ms|clock|"
    r"frame|frames|player|players|team|teams|event|events|match|matches|competition|stadium|club)(?:_|$)",
    re.IGNORECASE,
)
MAX_LIST: int = 32


def round_value(value: float | None, digits: int = 4) -> float | None:
    """Round a statistic so that repeated runs give identical text.

    Args:
        value: the statistic, or `None`.
        digits: decimals kept.

    Returns:
        The rounded value, or `None` for a missing or non-finite value.
    """
    if value is None:
        return None
    number: float = float(value)
    if not math.isfinite(number):
        return None
    rounded: float = round(number, digits)
    return 0.0 if rounded == 0 else rounded


def quantile_map(values: Sequence[float] | None, digits: int = 4) -> dict[str, JsonValue]:
    """Name the quantiles of `LEVELS` as `p10`, `p25`, ...

    Args:
        values: quantile values in the order of `LEVELS`.
        digits: decimals kept.

    Returns:
        A mapping from level label to rounded value (empty when no values exist).
    """
    if not values:
        return {}
    result: dict[str, JsonValue] = {}
    for level, value in zip(LEVELS, values, strict=True):
        result[f"p{round(level * 100)}"] = round_value(value, digits)
    return result


def quantile_sql(expression: str) -> str:
    """SQL for the continuous quantiles of an expression at `LEVELS`.

    Args:
        expression: a numeric SQL expression.

    Returns:
        The aggregate expression.
    """
    levels: str = ", ".join(str(level) for level in LEVELS)
    return f"quantile_cont({expression}, [{levels}])"


def assert_aggregate_only(document: Mapping[str, JsonValue], path: str = "") -> None:
    """Refuse a document that could carry row-level values.

    A key may not name an identifier, a person, a team, an event, a match, a frame or a time stamp,
    and no list may be longer than `MAX_LIST` items.

    Args:
        document: the calibration document or one of its parts.
        path: dotted location used in the error message.

    Raises:
        ValueError: when a forbidden key or an over-long list is found.
    """
    for key, value in document.items():
        location: str = f"{path}.{key}" if path else key
        if FORBIDDEN_KEY.search(key):
            raise ValueError(f"Row-level key is not allowed in the calibration: {location}")
        check_value(value, location)


def check_value(value: JsonValue, location: str) -> None:
    """Apply `assert_aggregate_only` to a nested value.

    Args:
        value: any JSON value.
        location: dotted location used in the error message.

    Raises:
        ValueError: when a forbidden key or an over-long list is found.
    """
    if isinstance(value, dict):
        assert_aggregate_only(value, location)
    elif isinstance(value, list):
        if len(value) > MAX_LIST:
            raise ValueError(f"List too long for an aggregate at {location}")
        for item in value:
            check_value(item, location)


class Store:
    """Read-only access to the processed store with conservative resource limits."""

    def __init__(self, database: Path) -> None:
        """Open the database read-only.

        Args:
            database: path to the processed DuckDB store.
        """
        self.con: duckdb.DuckDBPyConnection = duckdb.connect(str(database), read_only=True)
        self.con.execute("SET threads=2")
        self.con.execute("SET memory_limit='1GB'")
        self.con.execute("SET preserve_insertion_order=false")

    def rows(self, sql: str, params: Sequence[object] = ()) -> list[tuple[object, ...]]:
        """Run a query and return all rows (only ever used for aggregated results).

        Args:
            sql: the query.
            params: positional parameters.

        Returns:
            The result rows.
        """
        return self.con.execute(sql, list(params)).fetchall()

    def one(self, sql: str, params: Sequence[object] = ()) -> tuple[object, ...]:
        """Run a query that returns exactly one aggregated row.

        Args:
            sql: the query.
            params: positional parameters.

        Returns:
            The single row.
        """
        row: tuple[object, ...] | None = self.con.execute(sql, list(params)).fetchone()
        if row is None:
            raise ValueError("Aggregate query returned no row")
        return row

    def close(self) -> None:
        """Close the connection."""
        self.con.close()


def number(value: object) -> float | None:
    """Convert a database value to a float.

    Args:
        value: a value returned by DuckDB.

    Returns:
        The float, or `None` when the value is missing or not numeric.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def number_list(value: object) -> list[float] | None:
    """Convert a DuckDB list of quantiles to floats.

    Args:
        value: a list returned by `quantile_cont`.

    Returns:
        The floats, or `None` when the list is missing.
    """
    if not isinstance(value, list):
        return None
    result: list[float] = []
    for item in value:
        converted: float | None = number(item)
        if converted is None:
            return None
        result.append(converted)
    return result


def text(value: object) -> str:
    """Convert a database value to a string label.

    Args:
        value: a value returned by DuckDB.

    Returns:
        The string, or an empty string for `None`.
    """
    return "" if value is None else str(value)


def prepare(store: Store) -> float:
    """Create temporary views shared by the queries and return the played minutes.

    `attack` gives the attacking direction (+1 or -1 along x) of every team in every period.
    `roles` maps every player of the two matches to a movement group and position.

    Args:
        store: the open store.

    Returns:
        Total played minutes over all periods of the configured matches.
    """
    store.con.execute(
        """CREATE OR REPLACE TEMP TABLE attack AS
        SELECT t.match_id, t.team_id, p.period,
               CASE WHEN (t.side = 'home') = (json_extract_string(m.home_team_side, '$[' || (p.period - 1) || ']')
                         = 'left_to_right') THEN 1 ELSE -1 END AS sign
        FROM teams t JOIN matches m USING (match_id)
        CROSS JOIN (SELECT UNNEST([1, 2]) AS period) p"""
    )
    mapping: str = ", ".join(f"('{name}', '{group}')" for name, group in GROUP_OF_POSITION.items())
    store.con.execute(
        f"""CREATE OR REPLACE TEMP TABLE roles AS
        SELECT pl.match_id, pl.player_id, pl.team_id, pl.position_name AS position, g.grp
        FROM players pl JOIN (VALUES {mapping}) g(position, grp) ON g.position = pl.position_name"""
    )
    minutes: float | None = number(
        store.one(
            """SELECT SUM(span) / 60000.0 FROM (
               SELECT MAX(timestamp_ms) - MIN(timestamp_ms) AS span FROM tracking_ball
               WHERE period IS NOT NULL AND timestamp_ms IS NOT NULL GROUP BY match_id, period)"""
        )[0]
    )
    if minutes is None or minutes <= 0:
        raise ValueError("The store holds no played time")
    return minutes


def match_summary(store: Store) -> dict[str, JsonValue]:
    """Pitch size and the number of matches pooled.

    Args:
        store: the open store.

    Returns:
        Pitch dimensions and the pooled match count.
    """
    row: tuple[object, ...] = store.one("SELECT COUNT(*), AVG(pitch_length), AVG(pitch_width) FROM matches")
    return {
        "n_games_pooled": int(number(row[0]) or 0),
        "pitch_length_m": round_value(number(row[1]), 2),
        "pitch_width_m": round_value(number(row[2]), 2),
    }


def tracking_summary(store: Store) -> dict[str, JsonValue]:
    """Detection shares of players and ball in the 10 Hz tracking.

    Args:
        store: the open store.

    Returns:
        Detection shares and the tracking rate.
    """
    players: tuple[object, ...] = store.one(
        "SELECT AVG(is_detected::INT) FROM tracking_players WHERE period IS NOT NULL"
    )
    ball: tuple[object, ...] = store.one(
        """SELECT AVG(is_detected::INT), AVG((possession_group IS NOT NULL)::INT) FROM tracking_ball
           WHERE period IS NOT NULL"""
    )
    heights: tuple[object, ...] = store.one(
        f"SELECT {quantile_sql('z')} FROM tracking_ball WHERE period IS NOT NULL AND is_detected AND z IS NOT NULL"
    )
    return {
        "rate_hz": 10,
        "person_detected_share": round_value(number(players[0])),
        "ball_detected_share": round_value(number(ball[0])),
        "ball_possession_assigned_share": round_value(number(ball[1])),
        "ball_height_m": quantile_map(number_list(heights[0]), 3),
    }


def kinematics(store: Store) -> dict[str, JsonValue]:
    """Speed, acceleration, distance and high-intensity statistics per movement group.

    Acceleration is the change of speed over 400 ms (four 10 Hz samples), the window used by the
    body-load rules. Only detected samples with a complete velocity window are used.

    Args:
        store: the open store.

    Returns:
        One entry per movement group.
    """
    store.con.execute(
        """CREATE OR REPLACE TEMP TABLE kin AS
        SELECT r.grp, k.match_id, k.period, k.player_id, k.timestamp_ms, k.speed_mps,
               (k.speed_mps - LAG(k.speed_mps, 4) OVER w) / 0.4 AS accel,
               k.timestamp_ms - LAG(k.timestamp_ms, 4) OVER w AS gap
        FROM player_kinematics_10hz k JOIN roles r USING (match_id, player_id)
        WHERE k.is_detected AND k.velocity_window_detected AND isfinite(k.speed_mps)
        WINDOW w AS (PARTITION BY k.match_id, k.period, k.player_id ORDER BY k.timestamp_ms)"""
    )
    result: dict[str, JsonValue] = {}
    for row in store.rows(
        f"""SELECT grp, {quantile_sql("speed_mps")},
               {quantile_sql("CASE WHEN gap = 400 AND accel > 0 THEN accel END")},
               {quantile_sql("CASE WHEN gap = 400 AND accel < 0 THEN -accel END")},
               AVG((speed_mps >= {HIGH_INTENSITY_MPS})::INT), AVG((speed_mps >= {SPRINT_MPS})::INT),
               AVG(speed_mps) * 60, COUNT(*)
           FROM kin GROUP BY grp ORDER BY grp"""
    ):
        result[text(row[0])] = {
            "speed_mps": quantile_map(number_list(row[1]), 3),
            "accel_mps2": quantile_map(number_list(row[2]), 3),
            "decel_mps2": quantile_map(number_list(row[3]), 3),
            "high_intensity_share": round_value(number(row[4])),
            "sprint_share": round_value(number(row[5])),
            "distance_m_per_min": round_value(number(row[6]), 1),
        }
    for row in store.rows(
        f"""WITH flagged AS (
               SELECT grp, match_id, period, player_id, timestamp_ms, speed_mps >= {SPRINT_MPS} AS fast,
                      timestamp_ms - LAG(timestamp_ms) OVER w AS step,
                      LAG(speed_mps >= {SPRINT_MPS}) OVER w AS was_fast
               FROM kin WINDOW w AS (PARTITION BY match_id, period, player_id ORDER BY timestamp_ms)),
           starts AS (
               SELECT grp, match_id, period, player_id, timestamp_ms,
                      SUM((fast AND (was_fast IS NOT TRUE OR step <> 100))::INT) OVER w2 AS run
               FROM flagged WHERE fast
               WINDOW w2 AS (PARTITION BY match_id, period, player_id ORDER BY timestamp_ms)),
           runs AS (
               SELECT grp, match_id, period, player_id, run, (MAX(timestamp_ms) - MIN(timestamp_ms) + 100) / 1000.0
                      AS seconds
               FROM starts GROUP BY ALL),
           exposure AS (SELECT grp, COUNT(*) / 600.0 AS minutes FROM kin GROUP BY grp)
           SELECT r.grp, COUNT(*) FILTER (WHERE seconds >= 1.0) / ANY_VALUE(e.minutes) * 10,
                  {quantile_sql("CASE WHEN seconds >= 1.0 THEN seconds END")}
           FROM runs r JOIN exposure e USING (grp) GROUP BY r.grp ORDER BY r.grp"""
    ):
        entry: JsonValue = result.get(text(row[0]))
        if isinstance(entry, dict):
            entry["sprints_per_10min"] = round_value(number(row[1]), 3)
            entry["sprint_duration_s"] = quantile_map(number_list(row[2]), 2)
    return result


def formation(store: Store) -> dict[str, JsonValue]:
    """Role anchors relative to the outfield centroid, team shape and how the block follows the ball.

    Every fifth tracking frame is used. Coordinates are in the team's attacking frame.

    Args:
        store: the open store.

    Returns:
        Anchors per position, shape quantiles and centroid-ball regressions, in and out of possession.
    """
    store.con.execute(
        """CREATE OR REPLACE TEMP TABLE shape_rows AS
        SELECT tp.match_id, tp.period, tp.timestamp_ms, r.team_id, r.position, r.grp,
               a.sign * tp.x AS x, a.sign * tp.y AS y, a.sign * b.x AS bx, a.sign * b.y AS by_,
               CASE WHEN b.possession_group IS NULL THEN NULL
                    WHEN (b.possession_group = 'home team') = (t.side = 'home') THEN 'in_possession'
                    ELSE 'out_of_possession' END AS state
        FROM tracking_players tp
        JOIN roles r ON r.match_id = tp.match_id AND r.player_id = tp.player_id
        JOIN attack a ON a.match_id = tp.match_id AND a.team_id = r.team_id AND a.period = tp.period
        JOIN teams t ON t.match_id = tp.match_id AND t.team_id = r.team_id
        JOIN tracking_ball b ON b.match_id = tp.match_id AND b.frame = tp.frame
        WHERE tp.period IS NOT NULL AND tp.frame % 5 = 0 AND b.x IS NOT NULL"""
    )
    store.con.execute(
        """CREATE OR REPLACE TEMP TABLE centroids AS
        SELECT match_id, period, timestamp_ms, team_id, ANY_VALUE(state) AS state, ANY_VALUE(bx) AS bx,
               ANY_VALUE(by_) AS by_, AVG(x) AS cx, AVG(y) AS cy, MAX(x) - MIN(x) AS length, MAX(y) - MIN(y) AS width,
               COUNT(*) AS n
        FROM shape_rows WHERE grp <> 'goalkeeper' GROUP BY ALL HAVING COUNT(*) >= 9"""
    )
    anchors: dict[str, JsonValue] = {}
    for row in store.rows(
        """SELECT s.state, s.position, AVG(s.x - c.cx), AVG(s.y - c.cy), STDDEV_POP(s.x - c.cx), STDDEV_POP(s.y - c.cy)
           FROM shape_rows s JOIN centroids c USING (match_id, period, timestamp_ms, team_id)
           WHERE s.state IS NOT NULL GROUP BY ALL ORDER BY 1, 2"""
    ):
        state: str = text(row[0])
        bucket: JsonValue = anchors.setdefault(state, {})
        if isinstance(bucket, dict):
            bucket[text(row[1])] = {
                "dx_m": round_value(number(row[2]), 2),
                "dy_m": round_value(number(row[3]), 2),
                "sd_x_m": round_value(number(row[4]), 2),
                "sd_y_m": round_value(number(row[5]), 2),
            }
    shape: dict[str, JsonValue] = {}
    for row in store.rows(
        f"""SELECT state, {quantile_sql("length")}, {quantile_sql("width")},
               regr_slope(cx, bx), regr_intercept(cx, bx), regr_slope(cy, by_), regr_intercept(cy, by_),
               {quantile_sql("cx")}
           FROM centroids WHERE state IS NOT NULL GROUP BY state ORDER BY state"""
    ):
        shape[text(row[0])] = {
            "outfield_length_m": quantile_map(number_list(row[1]), 2),
            "outfield_width_m": quantile_map(number_list(row[2]), 2),
            "centroid_x_per_ball_x": round_value(number(row[3]), 4),
            "centroid_x_at_centre_m": round_value(number(row[4]), 2),
            "centroid_y_per_ball_y": round_value(number(row[5]), 4),
            "centroid_y_at_centre_m": round_value(number(row[6]), 2),
            "centroid_x_m": quantile_map(number_list(row[7]), 2),
        }
    goalkeeper: tuple[object, ...] = store.one(
        f"""SELECT {quantile_sql("s.x")}, {quantile_sql("ABS(s.y)")}
            FROM shape_rows s WHERE s.grp = 'goalkeeper'"""
    )
    return {
        "anchors": anchors,
        "shape": shape,
        "goalkeeper_x_m": quantile_map(number_list(goalkeeper[0]), 2),
        "goalkeeper_abs_y_m": quantile_map(number_list(goalkeeper[1]), 2),
    }


def field(name: str) -> str:
    """SQL extracting one raw Dynamic Events column as text.

    Args:
        name: the SkillCorner column.

    Returns:
        The SQL expression.
    """
    return f"NULLIF(json_extract_string(raw_json, '$.{name}'), '')"


def numeric(name: str) -> str:
    """SQL extracting one raw Dynamic Events column as a double.

    Args:
        name: the SkillCorner column.

    Returns:
        The SQL expression.
    """
    return f"TRY_CAST({field(name)} AS DOUBLE)"


def shares(rows: list[tuple[object, ...]]) -> dict[str, JsonValue]:
    """Turn `(label, count)` rows into shares that sum to one.

    Args:
        rows: labels with their counts.

    Returns:
        Label shares, with an empty label reported as `none`.
    """
    total: float = sum(number(row[1]) or 0.0 for row in rows)
    result: dict[str, JsonValue] = {}
    for row in rows:
        label: str = text(row[0]) or "none"
        result[label] = round_value((number(row[1]) or 0.0) / total if total else None)
    return result


def possessions(store: Store, minutes: float) -> dict[str, JsonValue]:
    """Player possessions, passes and shots.

    Args:
        store: the open store.
        minutes: played minutes, the denominator of every rate.

    Returns:
        Rates, outcome shares and distributions.
    """
    base: str = "FROM dynamic_events WHERE event_type = 'player_possession'"
    count: tuple[object, ...] = store.one(f"SELECT COUNT(*), {quantile_sql('end_timestamp_ms - timestamp_ms')} {base}")
    ends: list[tuple[object, ...]] = store.rows(f"SELECT {field('end_type')}, COUNT(*) {base} GROUP BY 1 ORDER BY 1")
    passes: tuple[object, ...] = store.one(
        f"""SELECT COUNT(*), AVG(({field("pass_outcome")} = 'successful')::INT),
               {quantile_sql(numeric("pass_distance"))}, {quantile_sql(numeric("player_targeted_xthreat"))},
               AVG(({field("pass_outcome")} = 'offside')::INT)
            {base} AND {field("end_type")} = 'pass'"""
    )
    flights: tuple[object, ...] = store.one(
        f"""WITH seq AS (
               SELECT match_id, period, player_id, frame_end, {field("end_type")} AS end_type,
                      {field("pass_outcome")} AS outcome,
                      TRY_CAST({field("player_targeted_id")} AS BIGINT) AS target,
                      LEAD(frame) OVER w AS next_start, LEAD(player_id) OVER w AS next_player
               {base} AND period IS NOT NULL
               WINDOW w AS (PARTITION BY match_id, period ORDER BY frame, row_number))
           SELECT {quantile_sql("(next_start - frame_end) / 10.0")}
           FROM seq WHERE end_type = 'pass' AND outcome = 'successful' AND next_player = target
             AND next_start > frame_end AND next_start - frame_end < 60"""
    )
    shots: tuple[object, ...] = store.one(
        f"SELECT COUNT(*), AVG(({field('lead_to_goal')} = 'True')::INT) {base} AND {field('end_type')} = 'shot'"
    )
    carries: tuple[object, ...] = store.one(f"SELECT AVG(({field('carry')} = 'True')::INT) {base}")
    n_possessions: float = number(count[0]) or 0.0
    return {
        "possessions_per_min": round_value(n_possessions / minutes, 3),
        "possession_duration_s": quantile_map([v / 1000 for v in number_list(count[1]) or []], 2),
        "carry_share": round_value(number(carries[0])),
        "end_type_shares": shares(ends),
        "passes_per_min": round_value((number(passes[0]) or 0.0) / minutes, 3),
        "pass_completion": round_value(number(passes[1])),
        "pass_offside_share": round_value(number(passes[4])),
        "pass_distance_m": quantile_map(number_list(passes[2]), 2),
        "pass_targeted_xthreat": quantile_map(number_list(passes[3]), 5),
        "pass_flight_s": quantile_map(number_list(flights[0]), 2),
        "shots_per_min": round_value((number(shots[0]) or 0.0) / minutes, 4),
        "shot_goal_share": round_value(number(shots[1])),
    }


def passing_options(store: Store) -> dict[str, JsonValue]:
    """Passing options per possession, their duration, xthreat and how often they were targeted.

    Args:
        store: the open store.

    Returns:
        Means, shares and distributions.
    """
    row: tuple[object, ...] = store.one(
        f"""SELECT COUNT(*), {quantile_sql(numeric("xthreat"))}, AVG({numeric("xthreat")}),
               {quantile_sql("end_timestamp_ms - timestamp_ms")},
               AVG(({field("targeted")} = 'True')::INT), AVG(({field("received")} = 'True')::INT)
           FROM dynamic_events WHERE event_type = 'passing_option'"""
    )
    possession_count: float = (
        number(store.one("SELECT COUNT(*) FROM dynamic_events WHERE event_type = 'player_possession'")[0]) or 1.0
    )
    return {
        "options_per_possession": round_value((number(row[0]) or 0.0) / possession_count, 3),
        "xthreat": quantile_map(number_list(row[1]), 5),
        "xthreat_mean": round_value(number(row[2]), 5),
        "duration_s": quantile_map([v / 1000 for v in number_list(row[3]) or []], 2),
        "targeted_share": round_value(number(row[4])),
        "received_share": round_value(number(row[5])),
    }


def engagements(store: Store, minutes: float) -> dict[str, JsonValue]:
    """On-ball engagements: rate, subtype mix, outcomes, duration and distance to the carrier.

    Args:
        store: the open store.
        minutes: played minutes.

    Returns:
        Rates, shares and distributions.
    """
    base: str = "FROM dynamic_events WHERE event_type = 'on_ball_engagement'"
    total: tuple[object, ...] = store.one(
        f"""SELECT COUNT(*), {quantile_sql("end_timestamp_ms - timestamp_ms")},
               AVG(({field("lead_to_shot")} = 'True')::INT), AVG(({field("pressing_chain")} = 'True')::INT),
               {quantile_sql(numeric("interplayer_distance_start"))}
            {base}"""
    )
    subtypes: list[tuple[object, ...]] = store.rows(f"SELECT event_subtype, COUNT(*) {base} GROUP BY 1 ORDER BY 1")
    outcomes: dict[str, JsonValue] = {}
    for subtype in [text(row[0]) for row in subtypes]:
        outcomes[subtype or "none"] = shares(
            store.rows(
                f"SELECT {field('end_type')}, COUNT(*) {base} AND event_subtype IS NOT DISTINCT FROM ? GROUP BY 1 "
                "ORDER BY 1",
                [subtype or None],
            )
        )
    return {
        "per_min": round_value((number(total[0]) or 0.0) / minutes, 3),
        "duration_s": quantile_map([v / 1000 for v in number_list(total[1]) or []], 2),
        "lead_to_shot_share": round_value(number(total[2])),
        "pressing_chain_share": round_value(number(total[3])),
        "start_distance_m": quantile_map(number_list(total[4]), 2),
        "subtype_shares": shares(subtypes),
        "end_type_shares_by_subtype": outcomes,
    }


def off_ball_runs(store: Store, minutes: float) -> dict[str, JsonValue]:
    """Off-ball runs: rate, subtype mix, duration, average speed and distance.

    Args:
        store: the open store.
        minutes: played minutes.

    Returns:
        Rates, shares and distributions.
    """
    base: str = "FROM dynamic_events WHERE event_type = 'off_ball_run'"
    total: tuple[object, ...] = store.one(
        f"""SELECT COUNT(*), {quantile_sql("end_timestamp_ms - timestamp_ms")},
               {quantile_sql(numeric("speed_avg") + " / 3.6")}, {quantile_sql(numeric("distance_covered"))},
               AVG(({field("targeted")} = 'True')::INT)
            {base}"""
    )
    subtypes: list[tuple[object, ...]] = store.rows(f"SELECT event_subtype, COUNT(*) {base} GROUP BY 1 ORDER BY 1")
    return {
        "per_min": round_value((number(total[0]) or 0.0) / minutes, 3),
        "duration_s": quantile_map([v / 1000 for v in number_list(total[1]) or []], 2),
        "speed_avg_mps": quantile_map(number_list(total[2]), 2),
        "distance_m": quantile_map(number_list(total[3]), 2),
        "targeted_share": round_value(number(total[4])),
        "subtype_shares": shares(subtypes),
    }


def phases(store: Store, minutes: float) -> dict[str, JsonValue]:
    """Phase-of-play mix, the paired out-of-possession phase and mean durations.

    Args:
        store: the open store.
        minutes: played minutes.

    Returns:
        Shares, pairs and durations per in-possession phase type.
    """
    rows: list[tuple[object, ...]] = store.rows(
        """SELECT in_possession_phase, mode(out_of_possession_phase), COUNT(*),
               AVG(end_timestamp_ms - start_timestamp_ms) / 1000.0
           FROM phases_of_play GROUP BY 1 ORDER BY 1"""
    )
    mix: dict[str, JsonValue] = {}
    total: float = sum(number(row[2]) or 0.0 for row in rows)
    for row in rows:
        mix[text(row[0])] = {
            "share": round_value((number(row[2]) or 0.0) / total),
            "out_of_possession": text(row[1]),
            "mean_duration_s": round_value(number(row[3]), 2),
        }
    return {"per_min": round_value(total / minutes, 3), "in_possession": mix}


def pose_quality(store: Store) -> dict[str, JsonValue]:
    """Pose presence, facing resolution and quality from the 25 Hz pose features.

    Args:
        store: the open store.

    Returns:
        Shares and quantiles.
    """
    row: tuple[object, ...] = store.one(
        f"""SELECT AVG(pose_present::INT), AVG((facing_status = 'resolved')::INT) FILTER (WHERE pose_present),
               AVG(orientation_confidence) FILTER (WHERE pose_present),
               {quantile_sql("worst_core_error_cm")} FILTER (WHERE pose_present),
               {quantile_sql("median_error_cm")} FILTER (WHERE pose_present),
               AVG(n_high_uncertainty) FILTER (WHERE pose_present)
           FROM pose_features_25hz"""
    )
    detected: tuple[object, ...] = store.one(
        """SELECT AVG(COALESCE(pf.pose_present, FALSE)::INT)
           FROM player_kinematics_10hz k
           LEFT JOIN pose_features_25hz pf ON pf.match_id = k.match_id AND pf.period = k.period
                AND pf.player_id = k.player_id AND pf.timestamp_ms = k.timestamp_ms
           WHERE k.is_detected AND k.timestamp_ms % 200 = 0"""
    )
    return {
        "rate_hz": 25,
        "present_share": round_value(number(row[0])),
        "present_share_when_tracked": round_value(number(detected[0])),
        "facing_resolved_share": round_value(number(row[1])),
        "orientation_confidence_mean": round_value(number(row[2]), 2),
        "worst_core_error_cm": quantile_map(number_list(row[3]), 2),
        "median_error_cm": quantile_map(number_list(row[4]), 2),
        "high_uncertainty_joints_mean": round_value(number(row[5]), 3),
    }


def posture_by_speed(store: Store) -> list[JsonValue]:
    """Median trunk lean and knee flexion in speed bins (pose and tracking aligned every 200 ms).

    Args:
        store: the open store.

    Returns:
        One entry per speed bin.
    """
    edges: str = ", ".join(str(edge) for edge in SPEED_BINS)
    result: list[JsonValue] = []
    for row in store.rows(
        f"""WITH aligned AS (
               SELECT k.speed_mps, pf.trunk_lean_deg,
                      (pf.left_knee_flexion_deg + pf.right_knee_flexion_deg) / 2 AS knee,
                      pf.stance_width_m
               FROM pose_features_25hz pf JOIN player_kinematics_10hz k
                 ON k.match_id = pf.match_id AND k.period = pf.period AND k.player_id = pf.player_id
                AND k.timestamp_ms = pf.timestamp_ms
               WHERE pf.pose_present AND pf.timestamp_ms % 200 = 0 AND k.is_detected AND isfinite(k.speed_mps)),
           binned AS (
               SELECT *, list_position(list_transform([{edges}], e -> speed_mps >= e), false) - 1 AS bin FROM aligned)
           SELECT bin, COUNT(*), median(trunk_lean_deg), quantile_cont(trunk_lean_deg, 0.9), median(knee),
                  median(stance_width_m)
           FROM binned WHERE bin >= 1 GROUP BY bin ORDER BY bin"""
    ):
        index: int = int(number(row[0]) or 1) - 1
        result.append(
            {
                "speed_min_mps": SPEED_BINS[index],
                "speed_max_mps": SPEED_BINS[index + 1],
                "trunk_lean_deg_p50": round_value(number(row[2]), 2),
                "trunk_lean_deg_p90": round_value(number(row[3]), 2),
                "knee_flexion_deg_p50": round_value(number(row[4]), 2),
                "stance_width_m_p50": round_value(number(row[5]), 3),
            }
        )
    return result


def skeleton_rows(store: Store) -> Iterator[str]:
    """Stream a deterministic subset of non-empty skeletons as JSON text.

    Args:
        store: the open store.

    Yields:
        The `joints_json` of every `POSE_STRIDE`-th observation that holds joints.
    """
    cursor: duckdb.DuckDBPyConnection = store.con.execute(
        """SELECT joints_json FROM pose_skeletons
           WHERE source_observation % ? = 0 AND joints_json IS NOT NULL AND joints_json <> 'null'""",
        [POSE_STRIDE],
    )
    while batch := cursor.fetchmany(2048):
        for row in batch:
            yield text(row[0])


def joint_point(joints: Mapping[str, object], name: str) -> tuple[np.ndarray, float] | None:
    """Coordinates and p90 error of one joint of a parsed skeleton.

    Args:
        joints: a parsed skeleton.
        name: the joint.

    Returns:
        `(xyz, p90_mae_cm)`, or `None` when the joint is missing or malformed.
    """
    item: object = joints.get(name)
    if not isinstance(item, dict):
        return None
    xyz: object = item.get("xyz")
    error: object = item.get("p90_mae_cm")
    if not isinstance(xyz, list) or len(xyz) != 3 or not all(isinstance(v, (int, float)) for v in xyz):
        return None
    if not isinstance(error, (int, float)):
        return None
    return np.asarray(xyz, dtype=float), float(error)


def anatomy(store: Store) -> dict[str, JsonValue]:
    """Per-joint p90 uncertainty, segment lengths and joint heights from a subset of skeletons.

    Args:
        store: the open store.

    Returns:
        Quantiles per joint and per segment.
    """
    errors: dict[str, list[float]] = {name: [] for name in JOINTS}
    heights: dict[str, list[float]] = {name: [] for name in ("midHip", "neck", "nose")}
    lengths: dict[str, list[float]] = {name: [] for name in SEGMENTS}
    missing: dict[str, int] = {name: 0 for name in JOINTS}
    observed: int = 0
    for raw in skeleton_rows(store):
        parsed: object = json.loads(raw)
        if not isinstance(parsed, dict) or not parsed:
            continue
        observed += 1
        points: dict[str, tuple[np.ndarray, float]] = {}
        for name in JOINTS:
            point: tuple[np.ndarray, float] | None = joint_point(parsed, name)
            if point is None:
                missing[name] += 1
                continue
            points[name] = point
            errors[name].append(point[1])
        for name, values in heights.items():
            if name in points:
                values.append(float(points[name][0][2]))
        for segment, pairs in SEGMENTS.items():
            measured: list[float] = [
                float(np.linalg.norm(points[a][0] - points[b][0])) for a, b in pairs if a in points and b in points
            ]
            if measured:
                lengths[segment].append(float(np.mean(measured)))
    if not observed:
        raise ValueError("No skeleton found in the store")
    levels: np.ndarray = np.asarray(LEVELS)

    def summary(values: list[float], digits: int) -> dict[str, JsonValue]:
        """Quantiles of a list of values at `LEVELS`."""
        return quantile_map([float(v) for v in np.quantile(np.asarray(values), levels)], digits) if values else {}

    return {
        "joint_p90_mae_cm": {name: summary(values, 2) for name, values in errors.items()},
        "joint_missing_share": {name: round_value(missing[name] / observed) for name in JOINTS},
        "joint_height_m": {name: summary(values, 3) for name, values in heights.items()},
        "segment_length_m": {name: summary(values, 3) for name, values in lengths.items()},
    }


def calibrate(database: Path) -> dict[str, JsonValue]:
    """Compute the complete calibration document.

    Args:
        database: path to the processed store.

    Returns:
        The aggregate-only calibration document.
    """
    store: Store = Store(database)
    try:
        minutes: float = prepare(store)
        pose: dict[str, JsonValue] = pose_quality(store)
        pose["posture_by_speed"] = posture_by_speed(store)
        pose.update(anatomy(store))
        document: dict[str, JsonValue] = {
            "calibration_version": CALIBRATION_VERSION,
            "lineage": "DERIVED aggregates (quantiles, means, shares, rates) of the configured SkillCorner matches",
            "units": "m, s, m/s, m/s2, deg, cm; positions in the attacking frame of each side",
            "summary": match_summary(store),
            "minutes_pooled": round_value(minutes, 1),
            "tracking": tracking_summary(store),
            "kinematics": kinematics(store),
            "formation": formation(store),
            "possessions": possessions(store, minutes),
            "passing_options": passing_options(store),
            "engagements": engagements(store, minutes),
            "off_ball_runs": off_ball_runs(store, minutes),
            "phases": phases(store, minutes),
            "pose": pose,
        }
    finally:
        store.close()
    assert_aggregate_only(document)
    return document


def main(argv: Sequence[str] | None = None) -> None:
    """Command-line entry point.

    Args:
        argv: command-line arguments (defaults to `sys.argv`).
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE, help="Processed store (read-only)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Calibration file to write")
    args: argparse.Namespace = parser.parse_args(argv)
    database: Path = args.database
    out: Path = args.out
    if not database.is_file():
        sys.exit(f"Processed store not found: {database}")
    document: dict[str, JsonValue] = calibrate(database)
    out.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"Calibration written to {out}")


if __name__ == "__main__":
    main()
