"""Tiny synthetic files in the official SkillCorner formats (no real match data).

Mirrors the source behaviours found in docs/data/SKILLCORNER_DATA_AUDIT.md:

* match clock overlap: period 1 runs 0-5.0 s, period 2 restarts at 3.0 s;
* null-period rows before kick-off and in the half-time gap;
* per-period `home_team_side`;
* Dynamic Events coordinates mirrored for `right_to_left` rows; EPV/pressure only on
  `player_possession`;
* a phase whose end frame crosses into period 2;
* a 25 Hz pose sample (`pose_frame = 2.5 * tracking_frame`) with labelled joints.
"""

from __future__ import annotations

import csv
import gzip
import json
import math
from pathlib import Path

MATCH_ID = 1925299
HOME, AWAY = 1802, 871
PLAYERS = {101: HOME, 102: HOME, 201: AWAY, 202: AWAY}
P1_FRAMES = range(10, 61)  # 0.0 s .. 5.0 s match clock
P2_FRAMES = range(70, 121)  # restarts at 3.0 s .. 8.0 s
P2_START_MS = 3000


def clock(frame: int) -> tuple[int | None, int | None]:
    """Period and match-clock milliseconds of a fixture tracking frame (`None, None` outside both periods)."""
    if frame in P1_FRAMES:
        return 1, (frame - 10) * 100
    if frame in P2_FRAMES:
        return 2, P2_START_MS + (frame - 70) * 100
    return None, None


def stamp(ms: int | None) -> str | None:
    """SkillCorner `HH:MM:SS.ff` timestamp for milliseconds, or `None`."""
    if ms is None:
        return None
    s = ms / 1000
    return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def position(player_id: int, frame: int) -> tuple[float, float]:
    """Deterministic synthetic position of a fixture player at a frame."""
    base = {101: -10.0, 102: -20.0, 201: 10.0, 202: 20.0}[player_id]
    return round(base + 0.05 * frame, 3), round(0.01 * player_id - 1.5, 3)


def write_match(folder: Path) -> dict[str, Path]:
    """Write a complete synthetic match (JSON, tracking, events, phases) to `folder` and return the paths."""
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "id": MATCH_ID,
        "date_time": "2024-12-21T09:00:00Z",
        "pitch_length": 105,
        "pitch_width": 68,
        "home_team": {"id": HOME, "name": "Home FC", "short_name": "Home", "acronym": "HOM"},
        "away_team": {"id": AWAY, "name": "Away FC", "short_name": "Away", "acronym": "AWY"},
        "home_team_kit": {"jersey_color": "#ff0000", "number_color": "#ffffff"},
        "away_team_kit": {"jersey_color": "#0000ff", "number_color": "#ffffff"},
        "home_team_score": 0,
        "away_team_score": 1,
        "stadium": {"name": "Synthetic"},
        "home_team_side": ["right_to_left", "left_to_right"],
        "match_periods": [
            {"period": 1, "start_frame": 10, "end_frame": 60},
            {"period": 2, "start_frame": 70, "end_frame": 120},
        ],
        "players": [
            {
                "id": pid,
                "team_id": team,
                "number": pid % 100,
                "first_name": "P",
                "last_name": str(pid),
                "short_name": f"P{pid}",
                "player_role": {"name": "Center Back", "position_group": "Central Defender"},
                "trackable_object": pid,
            }
            for pid, team in PLAYERS.items()
        ],
    }
    paths = {"match": folder / f"{MATCH_ID}_match.json"}
    paths["match"].write_text(json.dumps(meta), encoding="utf-8")

    paths["tracking"] = folder / f"{MATCH_ID}_tracking_extrapolated.jsonl"
    with paths["tracking"].open("w", encoding="utf-8") as fh:
        for frame in range(0, 121):
            period, ms = clock(frame)
            players = (
                []
                if period is None
                else [
                    {"x": position(pid, frame)[0], "y": position(pid, frame)[1], "player_id": pid, "is_detected": True}
                    for pid in PLAYERS
                ]
            )
            fh.write(
                json.dumps(
                    {
                        "frame": frame,
                        "timestamp": stamp(ms),
                        "period": period,
                        "ball_data": {
                            "x": None if period is None else 0.0,
                            "y": None if period is None else 0.0,
                            "z": None if period is None else 0.2,
                            "is_detected": None if period is None else True,
                        },
                        "possession": {"player_id": 201 if period else None, "group": "away team" if period else None},
                        "image_corners_projection": {},
                        "player_data": players,
                    }
                )
                + "\n"
            )

    paths["dynamic_events"] = folder / f"{MATCH_ID}_dynamic_events.csv"
    columns = [
        "event_id",
        "index",
        "match_id",
        "frame_start",
        "frame_end",
        "time_start",
        "period",
        "attacking_side",
        "event_type",
        "event_subtype",
        "player_id",
        "team_id",
        "x_start",
        "y_start",
        "overall_pressure_start",
        "time_to_impact_start",
        "passing_option_ease_start",
        "possession_epv_total",
    ]
    rows = []
    for i, (frame, pid) in enumerate([(20, 201), (40, 101), (80, 201), (100, 102)]):
        period, _ = clock(frame)
        team = PLAYERS[pid]
        role = "home" if team == HOME else "away"
        side = (
            meta["home_team_side"][period - 1]
            if role == "home"
            else ("left_to_right" if meta["home_team_side"][period - 1] == "right_to_left" else "right_to_left")
        )
        x, y = position(pid, frame)
        sign = -1 if side == "right_to_left" else 1
        rows.append(
            {
                "event_id": f"{i}_0",
                "index": i,
                "match_id": MATCH_ID,
                "frame_start": frame,
                "frame_end": frame + 3,
                "time_start": "00:00.0",
                "period": period,
                "attacking_side": side,
                "event_type": "player_possession",
                "event_subtype": "",
                "player_id": pid,
                "team_id": team,
                "x_start": sign * x,
                "y_start": sign * y,
                "overall_pressure_start": "low_pressure",
                "time_to_impact_start": "medium",
                "passing_option_ease_start": "easy",
                "possession_epv_total": 0.01 * i,
            }
        )
        rows.append(
            {
                "event_id": f"{i}_1",
                "index": i + 100,
                "match_id": MATCH_ID,
                "frame_start": frame,
                "frame_end": frame,
                "time_start": "00:00.0",
                "period": period,
                "attacking_side": side,
                "event_type": "passing_option",
                "event_subtype": "",
                "player_id": pid,
                "team_id": team,
                "x_start": "",
                "y_start": "",
                "overall_pressure_start": "",
                "time_to_impact_start": "",
                "passing_option_ease_start": "",
                "possession_epv_total": "",
            }
        )
    with paths["dynamic_events"].open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

    paths["phases_of_play"] = folder / f"{MATCH_ID}_phases_of_play.csv"
    with paths["phases_of_play"].open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "index",
                "match_id",
                "frame_start",
                "frame_end",
                "period",
                "attacking_side",
                "team_in_possession_id",
                "team_in_possession_phase_type",
                "team_out_of_possession_phase_type",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "index": 0,
                "match_id": MATCH_ID,
                "frame_start": 12,
                "frame_end": 75,
                "period": 1,
                "attacking_side": "left_to_right",
                "team_in_possession_id": AWAY,
                "team_in_possession_phase_type": "build_up",
                "team_out_of_possession_phase_type": "high_block",
            }
        )
        writer.writerow(
            {
                "index": 1,
                "match_id": MATCH_ID,
                "frame_start": 72,
                "frame_end": 118,
                "period": 2,
                "attacking_side": "right_to_left",
                "team_in_possession_id": AWAY,
                "team_in_possession_phase_type": "create",
                "team_out_of_possession_phase_type": "low_block",
            }
        )
    return paths


def body(x: float, y: float, facing_deg: float, err: float = 6.0) -> dict:
    """Synthetic labelled skeleton at (x, y) facing `facing_deg`, every joint with uncertainty `err`."""
    t = math.radians(facing_deg)
    fx, fy = math.cos(t), math.sin(t)
    rx, ry = fy, -fx

    def j(dx, dy, z):
        """One joint offset from the body origin, in SkillCorner's joint format."""
        return {"xyz": [round(x + dx, 4), round(y + dy, 4), z], "p90_mae_cm": err}

    joints = {
        "lShoulder": j(-0.19 * rx, -0.19 * ry, 1.45),
        "rShoulder": j(0.19 * rx, 0.19 * ry, 1.45),
        "lHip": j(-0.11 * rx, -0.11 * ry, 0.95),
        "rHip": j(0.11 * rx, 0.11 * ry, 0.95),
        "midHip": j(0, 0, 0.95),
        "neck": j(0, 0, 1.52),
        "lEar": j(-0.088 * rx, -0.088 * ry, 1.62),
        "rEar": j(0.088 * rx, 0.088 * ry, 1.62),
        "nose": j(0.13 * fx, 0.13 * fy, 1.6),
        "lKnee": j(-0.1 * rx, -0.1 * ry, 0.5),
        "rKnee": j(0.1 * rx, 0.1 * ry, 0.5),
        "lAnkle": j(-0.15 * rx, -0.15 * ry, 0.08),
        "rAnkle": j(0.15 * rx, 0.15 * ry, 0.08),
    }
    return joints


def write_pose_sample(folder: Path) -> Path:
    """Pose frames 2.5x tracking frames 80..90 (period 2); player 101 faces +x."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"sample_{MATCH_ID}_phase1.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for pose_frame in range(200, 226):
            tracking = pose_frame / 2.5
            ms = P2_START_MS + round((tracking - 70) * 100)
            x0, y0 = position(101, 80)
            fh.write(
                json.dumps(
                    {
                        "frame": pose_frame,
                        "timestamp": stamp(ms),
                        "period": 2,
                        "player_data": [
                            {"player_id": 101, "x": x0, "y": y0, "is_detected": True, "joints": body(x0, y0, 0.0)},
                            {"player_id": 201, "x": 10.0, "y": 0.5, "is_detected": False, "joints": None},
                        ],
                    }
                )
                + "\n"
            )
    return path


def add_engagement(folder: Path) -> None:
    """Append an official-format on_ball_engagement row (engager 101 on carrier 201, period 2)."""
    path = folder / f"{MATCH_ID}_dynamic_events.csv"
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    columns = list(rows[0]) + ["player_in_possession_id", "end_type", "lead_to_shot", "team_in_possession_phase_type"]
    x, y = position(101, 82)
    rows.append(
        {
            "event_id": "9_1",
            "index": 900,
            "match_id": MATCH_ID,
            "frame_start": 82,
            "frame_end": 86,
            "time_start": "00:00.0",
            "period": 2,
            "attacking_side": "left_to_right",
            "event_type": "on_ball_engagement",
            "event_subtype": "pressing",
            "player_id": 101,
            "team_id": HOME,
            "x_start": x,
            "y_start": y,
            "player_in_possession_id": 201,
            "end_type": "indirect_regain",
            "lead_to_shot": "False",
            "team_in_possession_phase_type": "build_up",
        }
    )
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, restval="")
        writer.writeheader()
        writer.writerows(rows)
