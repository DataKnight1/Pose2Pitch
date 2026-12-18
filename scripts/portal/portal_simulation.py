"""Original fictional training passages for the standalone viewer only. No competition inputs."""

from __future__ import annotations

import csv
import gzip
import json
import math
from pathlib import Path

MATCH_ID = 910001
HOME, AWAY = 901, 902
ROSTERS = {
    HOME: ("Aster Vale", "ASV", "#f7de46", "Arlen Bex Cato Dene Elin Fen Gil Harlan Ivo Jem Kit"),
    AWAY: ("North Quay", "NQU", "#79d7ff", "Lio Maren Nilo Orin Paz Quin Rian Soren Tav Uma Venn"),
}
ROLES = (
    "Goalkeeper",
    "Right Back",
    "Left Back",
    "Center Back",
    "Center Back",
    "Defensive Midfielder",
    "Right Winger",
    "Central Midfielder",
    "Center Forward",
    "Attacking Midfielder",
    "Left Winger",
)
GROUPS = (
    "Goalkeeper",
    "Full Back",
    "Full Back",
    "Central Defender",
    "Central Defender",
    "Midfielder",
    "Wide Attacker",
    "Midfielder",
    "Center Forward",
    "Midfielder",
    "Wide Attacker",
)
# Period, tracking-frame origin, period clock origin (ms), side attacking towards +x.
PERIODS = ((1, 10, 0, AWAY), (2, 150, 10000, HOME))
# Shirt, reception and release (seconds). Gaps are passes in flight.
TOUCHES = ((6, 0.0, 1.7), (8, 2.6, 4.6), (11, 5.6, 8.0), (9, 9.0, 12.0))


def player(team: int, shirt: int) -> int:
    """Map fictional shirts to IDs outside the two configured rosters."""
    return team * 100 + shirt


def metadata() -> dict:
    """Define the fictional sides and two short training passages."""
    result = dict(
        id=MATCH_ID,
        pitch_length=105,
        pitch_width=68,
        stadium={"name": "Training ground"},
        home_team_side=["right_to_left", "left_to_right"],
        home_team_score=0,
        away_team_score=0,
        players=[],
        match_periods=[dict(period=p, start_frame=f, end_frame=f + 120) for p, f, _, _ in PERIODS],
    )
    for side, team in (("home", HOME), ("away", AWAY)):
        name, code, colour, names = ROSTERS[team]
        result[side + "_team"] = dict(id=team, name=name, short_name=name, acronym=code)
        result[side + "_team_kit"] = dict(jersey_color=colour, number_color="#08231e")
        for number, alias in enumerate(names.split(), 1):
            pid = player(team, number)
            result["players"].append(
                dict(
                    id=pid,
                    team_id=team,
                    number=number,
                    first_name="",
                    last_name=alias,
                    short_name=alias,
                    trackable_object=pid,
                    player_role=dict(name=ROLES[number - 1], position_group=GROUPS[number - 1]),
                )
            )
    return result


def burst(t: float, start: float, end: float) -> float:
    """Integrated speed pulse with one second to reach full speed and one second to brake."""

    def ramp(x: float) -> float:
        """Distance under a unit ramp, continuing at constant velocity."""
        return x - 0.5 if x > 1 else 0.5 * max(0.0, x) ** 2

    return ramp(t - start) - ramp(t - end)


def shape(t: float, attack: int) -> dict[int, tuple[float, float]]:
    """An overlap down one flank followed by a cut inside. Reverse the flank after the break."""
    flank = 1 if attack == AWAY else -1
    run = burst(t, 3.2, 6.9 if flank == 1 else 6.5)
    cut = burst(t, 6, 9.5)
    width = 21 if flank == 1 else 24
    wing = 2 + 1.6 * t + 5.9 * run
    nine = 13 + 1.55 * t + 2.6 * cut
    forwards = [
        (-46 + 0.33 * t, 1),
        (-15 + 2 * t, -23),
        (-14 + 2.5 * t, 24),
        (-24 + 1.45 * t, -8),
        (-23 + 1.5 * t, 9),
        (-11 + 1.6 * t, 2),
        (6 + 2.2 * t, -21),
        (-4 + 1.9 * t, 12 - 0.35 * t),
        (nine, 1 + 0.32 * t),
        (4 + 1.95 * t, -5),
        (wing, width - 0.45 * t - 1.6 * cut),
    ]
    defenders = [
        (46 + 0.22 * t, 1 + 0.08 * t),
        (16 + 1.95 * t, -19),
        (14 + 1.72 * t + 2.55 * run, width - 4 + 0.26 * t - 1.8 * cut),
        (19 + 1.55 * t + 1.4 * cut, 4 + 0.16 * t),
        (18 + 1.75 * t, -6),
        (8 + 1.9 * t, -1),
        (-3 - 0.6 * t + 2.4 * burst(t, 2, 11), -4 + 0.45 * t),
        (2 + 1.9 * t - 4.1 * burst(t, 1.3, 2.4), 7 + 0.65 * t),
        (-13 + 1.5 * t, -9),
        (-6 + 1.55 * t, 5),
        (0 + 1.9 * t, -15),
    ]
    result = {}
    for team, points in ((attack, forwards), (HOME + AWAY - attack, defenders)):
        for shirt, (x, y) in enumerate(points, 1):
            result[player(team, shirt)] = (round(x, 4), round(flank * (y + 0.45 * math.sin(0.75 * t + shirt)), 4))
    return result


def ball(t: float, attack: int) -> tuple[int | None, float, float, float]:
    """Carry the ball just ahead of a player, or play a low pass between two moving teammates."""
    for i, (shirt, start, end) in enumerate(TOUCHES):
        pid = player(attack, shirt)
        if t <= end:
            x, y = shape(t, attack)[pid]
            return pid, x + 0.38, y, 0.11
        target, receive, _ = TOUCHES[i + 1]
        if t < receive:
            u = (t - end) / (receive - end)
            x, y = shape(end, attack)[pid]
            a, b = shape(receive, attack)[player(attack, target)]
            return None, x + 0.38 + u * (a - x), y + u * (b - y), 0.11 + 0.25 * math.sin(math.pi * u)
    raise ValueError("Outside passage")


def skeleton(pid: int, point: tuple, before: tuple, after: tuple, t: float, attack: int) -> dict:
    """Animate opposite arms and legs, a speed-dependent trunk lean and a flexed recovery leg."""
    x, y = point
    dx, dy = (after[0] - before[0]) * 12.5, (after[1] - before[1]) * 12.5
    speed = math.hypot(dx, dy)
    facing = math.atan2(dy, dx)
    if pid // 100 != attack:
        # The full-back opens up to run alongside the winger, then faces play again.
        turn = max(0.0, min(1.0, (speed - 1.9) / 2.3)) if pid % 100 == 3 else 0.0
        facing = (1 - turn) * (math.pi + 0.22 * math.sin(t + pid)) + turn * facing
    fx, fy = math.cos(facing), math.sin(facing)
    phase = 2 * math.pi * ((1.38 + 0.035 * (pid % 11)) * t + (pid % 11) / 11)
    lift = min(1.0, speed / 6)
    hip = 0.94 + 0.025 * lift * math.cos(2 * phase)
    lean = 0.045 + 0.14 * lift
    joints = {}

    def add(key: str, forward: float, side: float, z: float) -> None:
        """Project local metres into world coordinates with illustrative uncertainty."""
        joints[key] = {
            "xyz": [round(x + forward * fx + side * fy, 3), round(y + forward * fy - side * fx, 3), round(z, 3)],
            "p90_mae_cm": 5 + pid % 4,
        }

    add("midHip", 0, 0, hip)
    add("neck", lean, 0, hip + 0.56)
    add("nose", lean + 0.13, 0, hip + 0.67)
    for label, sign in (("l", -1), ("r", 1)):
        swing = sign * math.sin(phase) * lift
        thigh = 0.12 + 0.62 * swing
        shin = thigh - 0.30 - 0.95 * max(0.0, -sign * math.cos(phase)) * lift
        knee = 0.44 * math.sin(thigh)
        height = hip - 0.44 * math.cos(thigh)
        add(label + "Hip", 0, 0.1 * sign, hip)
        add(label + "Knee", knee, 0.1 * sign, height)
        ankle = knee + 0.43 * math.sin(shin)
        foot = max(0.076, height - 0.43 * math.cos(shin))
        add(label + "Ankle", ankle, 0.11 * sign, foot)
        add(label + "Heel", ankle - 0.05, 0.11 * sign, foot - 0.045)
        add(label + "BigToe", ankle + 0.16, 0.1 * sign, foot - 0.05)
        add(label + "Shoulder", lean, 0.19 * sign, hip + 0.5)
        add(label + "Elbow", lean - 0.12 - 0.16 * swing, 0.25 * sign, hip + 0.26)
        add(label + "Wrist", lean + 0.06 - 0.3 * swing, 0.24 * sign, hip + 0.12 - 0.1 * swing)
        add(label + "Ear", lean, 0.085 * sign, hip + 0.67)
    return joints


def stamp(ms: int) -> str:
    """Encode the synthetic match clock without inferring period from time."""
    return f"00:00:{ms/1000:05.2f}"


def frames(raw: Path, poses: Path) -> None:
    """Write independent 10 Hz tracking and 25 Hz joint streams from the continuous simulation."""
    with raw.open("w", encoding="utf-8") as tracking, gzip.open(poses, "wt", encoding="utf-8") as pose:
        for period, base, ms, attack in PERIODS:
            for i in range(121):
                t = i / 10
                owner, x, y, z = ball(t, attack)
                players = [dict(player_id=p, x=a, y=b, is_detected=True) for p, (a, b) in shape(t, attack).items()]
                row = dict(
                    frame=base + i,
                    timestamp=stamp(ms + i * 100),
                    period=period,
                    player_data=players,
                    ball_data=dict(x=x, y=y, z=z, is_detected=True),
                    possession=dict(player_id=owner, group="home team" if attack == HOME else "away team"),
                    image_corners_projection={},
                )
                print(json.dumps(row), file=tracking)
            for i in range(301):
                t = i / 25
                before, after = shape(t - 0.04, attack), shape(t + 0.04, attack)
                players = [
                    dict(
                        player_id=p,
                        x=a,
                        y=b,
                        is_detected=True,
                        joints=skeleton(p, (a, b), before[p], after[p], t, attack),
                    )
                    for p, (a, b) in shape(t, attack).items()
                ]
                print(
                    json.dumps(
                        dict(frame=base * 5 // 2 + i, timestamp=stamp(ms + i * 40), period=period, player_data=players)
                    ),
                    file=pose,
                )


def events() -> tuple[list[dict], list[dict]]:
    """Script passes and pressing from the same clock, shirts and coordinates used in the replay."""
    rows, phases = [], []
    for period, base, ms, attack in PERIODS:
        defence = HOME + AWAY - attack
        phases.append(
            dict(
                index=period - 1,
                match_id=MATCH_ID,
                frame_start=base,
                frame_end=base + 120,
                period=period,
                attacking_side="left_to_right",
                team_in_possession_id=attack,
                team_in_possession_phase_type="create",
                team_out_of_possession_phase_type="mid_block",
            )
        )

        def action(kind: str, team: int, shirt: int, start: float, end: float, **details: object) -> None:
            """Event coordinates use the actor's attacking side."""
            pid = player(team, shirt)
            x, y = shape(start, attack)[pid]
            sign = 1 if team == attack else -1
            rows.append(
                dict(
                    event_id=f"{period}_{len(rows)+1}",
                    index=len(rows),
                    match_id=MATCH_ID,
                    period=period,
                    frame_start=base + round(start * 10),
                    frame_end=base + round(end * 10),
                    time_start=stamp(ms + round(start * 1000)),
                    attacking_side="left_to_right" if sign == 1 else "right_to_left",
                    event_type=kind,
                    player_id=pid,
                    team_id=team,
                    x_start=sign * x,
                    y_start=sign * y,
                    **details,
                )
            )

        for i, (shirt, start, end) in enumerate(TOUCHES):
            fields = {}
            if i + 1 < len(TOUCHES):
                target, receive, _ = TOUCHES[i + 1]
                target_id = player(attack, target)
                locations = shape(end, attack)
                x, y = locations[player(attack, shirt)]
                a, b = locations[target_id]
                c, d = shape(receive, attack)[target_id]
                fields = dict(
                    end_type="pass",
                    pass_outcome="successful",
                    player_targeted_id=target_id,
                    player_targeted_xthreat=(0.025, 0.075, 0.16)[i],
                    x_end=x,
                    y_end=y,
                    player_targeted_x_pass=a,
                    player_targeted_y_pass=b,
                    player_targeted_x_reception=c,
                    player_targeted_y_reception=d,
                )
                for option in (7, 8, 9, 10, 11):
                    if option == shirt:
                        continue
                    value = fields["player_targeted_xthreat"] if option == target else 0.012 * option / 10
                    # Short passing windows along the actual run, with a value at each window end.
                    for tick in range(round(start * 10) + 2, round(end * 10) + 1, 3):
                        action(
                            "passing_option",
                            attack,
                            option,
                            (tick - 2) / 10,
                            tick / 10,
                            peak_passing_option_frame=base + tick,
                            xthreat=value * (0.6 + 0.4 * (tick / 10 - start) / (end - start)),
                            player_in_possession_id=player(attack, shirt),
                        )
            action("player_possession", attack, shirt, start, end, **fields)
        for shirt, carrier, start, end in ((8, 8, 3.2, 4.6), (3, 11, 7.2, 8.0), (4, 9, 10.2, 11.8)):
            action(
                "on_ball_engagement",
                defence,
                shirt,
                start,
                end,
                event_subtype="pressing",
                player_in_possession_id=player(attack, carrier),
                team_in_possession_phase_type="create",
                lead_to_shot=False,
            )
        for shirt, start, end, kind in ((11, 3.2, 5.6, "overlap"), (9, 6.1, 9.0, "run_in_behind")):
            action("off_ball_run", attack, shirt, start, end, event_subtype=kind)
    return rows, phases


def write(folder: Path) -> None:
    """Create the entire isolated input tree without using the configured store."""
    raw = folder / "data" / "raw" / str(MATCH_ID)
    poses = raw.parent / "bodypose_sample"
    raw.mkdir(parents=True)
    poses.mkdir()
    (raw / f"{MATCH_ID}_match.json").write_text(json.dumps(metadata()), encoding="utf-8")
    frames(raw / f"{MATCH_ID}_tracking_extrapolated.jsonl", poses / f"sample_{MATCH_ID}_simulation.jsonl.gz")
    for kind, rows in zip(("dynamic_events", "phases_of_play"), events(), strict=True):
        with (raw / f"{MATCH_ID}_{kind}.csv").open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=sorted(set().union(*(row.keys() for row in rows))))
            writer.writeheader()
            writer.writerows(rows)
