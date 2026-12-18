"""Source contracts for every SkillCorner source family.

Validators are pure, dependency-free and return `Issue` lists with stable codes, so
malformed or drifting source files are reported, never silently coerced. Severity:

* ``error``  – violates the documented schema; ingestion of that record is unsafe;
* ``warn``   – documented-plausible but noteworthy (e.g. extrapolated position off
               the pitch, joints on an undetected player).

Contract sources: upstream `README.md`, `data/bodypose/README.md`,
`src/data/pose_loading.py` (joint list) and the measurements in
docs/data/SKILLCORNER_DATA_AUDIT.md. Version: `source_contract_v1`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from pose2pitch.body.orientation import JOINT_NAMES

CONTRACT_VERSION = "source_contract_v1"
PERIODS = (1, 2, 3, 4, 5)
SIDES = ("left_to_right", "right_to_left")
POSSESSION_GROUPS = ("home team", "away team", None)
EVENT_TYPES = ("player_possession", "passing_option", "on_ball_engagement", "off_ball_run")
TIMESTAMP_RE = re.compile(r"^\d{2}:\d{2}:\d{2}(\.\d{1,3})?$")
#: SkillCorner populates these families only on player_possession rows (upstream README).
POSSESSION_ONLY_COLUMNS = (
    "possession_epv_for_start",
    "possession_epv_for_end",
    "possession_epv_against_start",
    "possession_epv_against_end",
    "possession_epv_delta_for",
    "possession_epv_delta_against",
    "possession_epv_total",
    "pass_reception_epv_for",
    "pass_reception_epv_against",
    "pass_epv_delta_for",
    "pass_epv_delta_against",
    "pass_epv_total",
    "overall_pressure_start",
    "overall_pressure_end",
    "reception_difficulty_start",
    "space_constraint_start",
    "time_to_impact_start",
    "time_to_impact_end",
    "passing_option_ease_start",
    "passing_option_ease_end",
)
EVENT_REQUIRED = (
    "event_id",
    "index",
    "match_id",
    "frame_start",
    "frame_end",
    "period",
    "event_type",
    "player_id",
    "team_id",
    "attacking_side",
)
PHASE_REQUIRED = (
    "index",
    "match_id",
    "frame_start",
    "frame_end",
    "period",
    "team_in_possession_id",
    "team_in_possession_phase_type",
    "team_out_of_possession_phase_type",
)
PITCH_MARGIN_M = 10.0


@dataclass(frozen=True)
class Issue:
    """One source-contract finding: code, severity (`error`/`warn`), field and message."""

    code: str
    severity: str
    field: str
    message: str


def _issue(out: list, code: str, field: str, message: str, severity: str = "error") -> None:
    """Append an `Issue` to `out`."""
    out.append(Issue(code, severity, field, message))


def _is_int(value: Any) -> bool:
    """True for an int that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value: Any) -> bool:
    """True for a finite int or float that is not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _csv_int(value: Any) -> int | None:
    """Integer value of a CSV cell (accepts `12.0`), or `None` if empty or not integral."""
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else None


def validate_match_metadata(meta: Mapping[str, Any]) -> list[Issue]:
    """Check the match JSON: required keys, pitch size, players and per-period attacking sides."""
    out: list[Issue] = []
    for key in (
        "id",
        "home_team",
        "away_team",
        "pitch_length",
        "pitch_width",
        "players",
        "home_team_side",
        "match_periods",
    ):
        if key not in meta:
            _issue(out, "missing_field", key, f"match metadata lacks '{key}'")
    for side in ("home_team", "away_team"):
        team = meta.get(side)
        if side in meta and (not isinstance(team, Mapping) or not _is_int(team.get("id"))):
            _issue(out, "bad_team", side, f"{side} must be an object with an integer id")
    for key in ("pitch_length", "pitch_width"):
        if key in meta and (not _is_num(meta[key]) or meta[key] <= 0):
            _issue(out, "bad_pitch", key, f"{key} must be a positive number")
    periods = meta.get("match_periods") or []
    for i, period in enumerate(periods if isinstance(periods, list) else []):
        start, end = period.get("start_frame"), period.get("end_frame")
        if period.get("period") not in PERIODS:
            _issue(out, "bad_period", f"match_periods[{i}].period", "unknown period")
        if not (_is_int(start) and _is_int(end)) or start > end:
            _issue(out, "bad_period_frames", f"match_periods[{i}]", "start_frame/end_frame missing or inverted")
    sides = meta.get("home_team_side")
    if "home_team_side" in meta:
        if not isinstance(sides, list) or any(s not in SIDES for s in sides):
            _issue(out, "bad_home_team_side", "home_team_side", "must list left_to_right/right_to_left per period")
        elif isinstance(periods, list) and periods and len(sides) < len(periods):
            _issue(out, "home_team_side_short", "home_team_side", "fewer directions than periods")
    team_ids = {meta.get(s, {}).get("id") for s in ("home_team", "away_team") if isinstance(meta.get(s), Mapping)}
    seen: set[Any] = set()
    for i, player in enumerate(meta.get("players") or []):
        pid = player.get("id")
        if not _is_int(pid):
            _issue(out, "bad_player_id", f"players[{i}].id", "player id must be an integer")
        elif pid in seen:
            _issue(out, "duplicate_player", f"players[{i}].id", f"player {pid} listed twice")
        seen.add(pid)
        if team_ids and player.get("team_id") not in team_ids:
            _issue(out, "player_team_unknown", f"players[{i}].team_id", "team_id is neither home nor away")
    return out


def _validate_xy(
    out: list[Issue], x: Any, y: Any, field: str, pitch: tuple[float, float] | None, severity: str = "warn"
) -> None:
    """Check that a coordinate pair is both null or both finite and close to the pitch."""
    if x is None and y is None:
        return
    if not (_is_num(x) and _is_num(y)):
        _issue(out, "bad_coordinate", field, "x/y must both be finite numbers or both null", "error")
        return
    if pitch and (abs(x) > pitch[0] / 2 + PITCH_MARGIN_M or abs(y) > pitch[1] / 2 + PITCH_MARGIN_M):
        _issue(
            out, "off_pitch", field, f"({x:.1f}, {y:.1f}) is more than {PITCH_MARGIN_M} m outside the pitch", severity
        )


def validate_tracking_frame(record: Mapping[str, Any], pitch: tuple[float, float] | None = None) -> list[Issue]:
    """Check one tracking JSONL record: frame, period/timestamp pairing, ball and player entries."""
    out: list[Issue] = []
    if not _is_int(record.get("frame")) or record["frame"] < 0:
        _issue(out, "bad_frame", "frame", "frame must be a non-negative integer")
    period, stamp = record.get("period"), record.get("timestamp")
    if period is not None and period not in PERIODS:
        _issue(out, "bad_period", "period", f"unknown period {period!r}")
    if stamp is not None and (not isinstance(stamp, str) or not TIMESTAMP_RE.match(stamp)):
        _issue(out, "bad_timestamp", "timestamp", f"timestamp {stamp!r} is not HH:MM:SS.ff")
    if (period is None) != (stamp is None):
        _issue(out, "period_timestamp_mismatch", "period", "period and timestamp must be both null or both set")
    players = record.get("player_data")
    if not isinstance(players, list):
        _issue(out, "bad_player_data", "player_data", "player_data must be a list")
        players = []
    if period is None and players:
        _issue(out, "players_without_period", "player_data", "players present on a null-period frame")
    ball = record.get("ball_data")
    if not isinstance(ball, Mapping):
        _issue(out, "bad_ball", "ball_data", "ball_data must be an object")
    else:
        _validate_xy(out, ball.get("x"), ball.get("y"), "ball_data", pitch)
        if ball.get("z") is not None and not _is_num(ball.get("z")):
            _issue(out, "bad_coordinate", "ball_data.z", "z must be a finite number or null")
    possession = record.get("possession")
    if not isinstance(possession, Mapping) or possession.get("group") not in POSSESSION_GROUPS:
        _issue(out, "bad_possession", "possession", "possession.group must be 'home team', 'away team' or null")
    seen: set[Any] = set()
    for i, player in enumerate(players):
        pid = player.get("player_id") if isinstance(player, Mapping) else None
        if not _is_int(pid):
            _issue(out, "bad_player_id", f"player_data[{i}].player_id", "player_id must be an integer")
            continue
        if pid in seen:
            _issue(out, "duplicate_player", f"player_data[{i}]", f"player {pid} appears twice in frame")
        seen.add(pid)
        if not isinstance(player.get("is_detected"), bool):
            _issue(out, "bad_detection_flag", f"player_data[{i}].is_detected", "is_detected must be boolean")
        _validate_xy(out, player.get("x"), player.get("y"), f"player_data[{i}]", pitch)
    return out


def validate_joints(joints: Any, field: str = "joints") -> list[Issue]:
    """Check a pose joint object: known joint names, complete set, xyz triples and uncertainties."""
    out: list[Issue] = []
    if joints is None:
        return out
    if not isinstance(joints, Mapping):
        _issue(out, "bad_joints", field, "joints must be an object or null")
        return out
    unknown = sorted(set(joints) - set(JOINT_NAMES))
    if unknown:
        _issue(out, "unknown_joint", field, f"unknown joint names {unknown}")
    missing = [name for name in JOINT_NAMES if name not in joints]
    if missing:
        _issue(out, "partial_joint_set", field, f"{len(missing)} documented joints absent", "warn")
    for name, item in joints.items():
        if item is None:
            continue
        if not isinstance(item, Mapping):
            _issue(out, "bad_joint", f"{field}.{name}", "joint must be an object with xyz and p90_mae_cm")
            continue
        xyz = item.get("xyz")
        if not isinstance(xyz, list) or len(xyz) != 3 or not all(_is_num(v) for v in xyz):
            _issue(out, "bad_joint_xyz", f"{field}.{name}", "xyz must be three finite numbers")
        error = item.get("p90_mae_cm")
        if not _is_num(error) or error < 0:
            _issue(out, "bad_uncertainty", f"{field}.{name}", "p90_mae_cm must be a non-negative number")
    return out


def validate_pose_frame(record: Mapping[str, Any], pitch: tuple[float, float] | None = None) -> list[Issue]:
    """Check one body-pose JSONL record: frame, period, timestamp and every player's joints."""
    out: list[Issue] = []
    if not _is_int(record.get("frame")) or record["frame"] < 0:
        _issue(out, "bad_frame", "frame", "pose frame must be a non-negative integer")
    if record.get("period") not in PERIODS:
        _issue(out, "bad_period", "period", "pose frames must carry a known period")
    stamp = record.get("timestamp")
    if not isinstance(stamp, str) or not TIMESTAMP_RE.match(stamp):
        _issue(out, "bad_timestamp", "timestamp", f"timestamp {stamp!r} is not HH:MM:SS.ff")
    players = record.get("player_data")
    if not isinstance(players, list):
        _issue(out, "bad_player_data", "player_data", "player_data must be a list")
        return out
    seen: set[Any] = set()
    for i, player in enumerate(players):
        pid = player.get("player_id") if isinstance(player, Mapping) else None
        if not _is_int(pid):
            _issue(out, "bad_player_id", f"player_data[{i}].player_id", "player_id must be an integer")
            continue
        if pid in seen:
            _issue(out, "duplicate_player", f"player_data[{i}]", f"player {pid} appears twice in pose frame")
        seen.add(pid)
        joints = player.get("joints")
        out.extend(validate_joints(joints, f"player_data[{i}].joints"))
        if joints and player.get("is_detected") is False:
            _issue(out, "pose_on_undetected", f"player_data[{i}]", "joints present for an undetected player", "warn")
        _validate_xy(out, player.get("x"), player.get("y"), f"player_data[{i}]", pitch)
    return out


def validate_event_row(row: Mapping[str, Any]) -> list[Issue]:
    """Check one Dynamic Events CSV row: required columns, frame order and period."""
    out: list[Issue] = []
    for key in EVENT_REQUIRED:
        if key not in row:
            _issue(out, "missing_column", key, f"dynamic events lack column '{key}'")
    if out:
        return out
    start, end = _csv_int(row["frame_start"]), _csv_int(row["frame_end"])
    if start is None or end is None or end < start:
        _issue(out, "bad_frames", "frame_start", "frame_start/frame_end missing or inverted")
    if _csv_int(row["period"]) not in PERIODS:
        _issue(out, "bad_period", "period", f"unknown period {row['period']!r}")
    if row["event_type"] not in EVENT_TYPES:
        _issue(out, "unknown_event_type", "event_type", f"unknown event_type {row['event_type']!r}")
    if row["attacking_side"] not in SIDES:
        _issue(out, "bad_attacking_side", "attacking_side", f"unknown attacking_side {row['attacking_side']!r}")
    if _csv_int(row["player_id"]) is None:
        _issue(out, "bad_player_id", "player_id", "player_id must be an integer")
    if row["event_type"] != "player_possession":
        populated = [c for c in POSSESSION_ONLY_COLUMNS if row.get(c) not in (None, "")]
        if populated:
            _issue(
                out,
                "context_on_non_possession",
                populated[0],
                f"{len(populated)} possession-only columns populated on a {row['event_type']} row",
            )
    return out


def validate_phase_row(row: Mapping[str, Any]) -> list[Issue]:
    """Check one phases-of-play CSV row: required columns, frame order and period."""
    out: list[Issue] = []
    for key in PHASE_REQUIRED:
        if key not in row:
            _issue(out, "missing_column", key, f"phases lack column '{key}'")
    if out:
        return out
    start, end = _csv_int(row["frame_start"]), _csv_int(row["frame_end"])
    if start is None or end is None or end < start:
        _issue(out, "bad_frames", "frame_start", "frame_start/frame_end missing or inverted")
    if _csv_int(row["period"]) not in PERIODS:
        _issue(out, "bad_period", "period", f"unknown period {row['period']!r}")
    return out


def summarize(issues: Iterable[Issue]) -> dict[str, dict[str, int]]:
    """`{severity: {code: count}}` for reports."""
    out: dict[str, dict[str, int]] = {}
    for issue in issues:
        bucket = out.setdefault(issue.severity, {})
        bucket[issue.code] = bucket.get(issue.code, 0) + 1
    return out
