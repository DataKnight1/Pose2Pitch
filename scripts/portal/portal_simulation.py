"""Seeded synthetic match for the public Pose2Pitch demonstration. It holds no competition rows.

The simulation is driven by `simulation_calibration.json`: aggregate quantiles, shares and rates
that `calibrate_simulation.py` derives from the processed SkillCorner store. Clubs, players, kits
and venue are invented. It writes the SkillCorner file formats that `scripts/pipeline/process_data.py`
reads (match JSON, 10 Hz tracking JSONL, 25 Hz pose JSONL, Dynamic Events and Phases of Play CSV),
so the public demonstration runs the real pipeline end to end.

Coordinates follow SkillCorner tracking: metres, origin at the pitch centre, x along the long side.
Dynamic Events coordinates are attack-normalised (rows attacking right to left are mirrored).

Modelling choices that shape what the demonstration shows:

* Two halves of 3 min 18 s and 3 min 12 s. The second-half clock starts at 03:00, so the match clock
  repeats across periods as it does in the real files (ADR-0004).
* Players steer towards calibrated role anchors relative to a team centroid that follows the ball,
  within calibrated speed and acceleration limits. Pressers chase the carrier, runners attack space
  and the nearest defender tracks a runner.
* Event mix, durations, distances, pass flight times and speeds follow the calibration. Engagement,
  run and phase density is thinned because each of them adds a large replay record to the
  size-bounded page; shots are denser than in real play so that both sides score in seven minutes.
* A broadcast camera follows the ball. Players outside its footprint are extrapolated
  (`is_detected` false); after goals and stoppages the feed shows a replay and nothing is detected.
* Pose exists only for detected players near the ball, the passage the page can carry, with short
  detection dropouts and occasional high-uncertainty joints. Missing pose stays missing. Engaged
  defenders and carriers keep their pose around each engagement.
"""

from __future__ import annotations

import csv
import functools
import gzip
import json
import math
import random
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

MATCH_ID: int = 910001
HOME: int = 901
AWAY: int = 902
SEED: int = 20261218
CALIBRATION: Path = Path(__file__).resolve().with_name("simulation_calibration.json")

#: Recursive JSON value read from the calibration file or written to the source files.
JsonValue = float | int | str | bool | None | list["JsonValue"] | dict[str, "JsonValue"]

ROSTERS: dict[int, tuple[str, str, str, str]] = {
    HOME: ("Aster Vale", "ASV", "#f7de46", "Arlen Bex Cato Dene Elin Fen Gil Harlan Ivo Jem Kit"),
    AWAY: ("North Quay", "NQU", "#79d7ff", "Lio Maren Nilo Orin Paz Quin Rian Soren Tav Uma Venn"),
}
NUMBER_COLOURS: dict[int, str] = {HOME: "#08231e", AWAY: "#08231e"}


class Role(NamedTuple):
    """One shirt of the 4-2-3-1: calibration anchor, SkillCorner group, acronym and movement group."""

    position: str
    position_group: str
    acronym: str
    movement: str


ROLES: tuple[Role, ...] = (
    Role("Goalkeeper", "Goalkeeper", "GK", "goalkeeper"),
    Role("Right Back", "Full Back", "RB", "full_back"),
    Role("Left Back", "Full Back", "LB", "full_back"),
    Role("Right Center Back", "Central Defender", "RCB", "central_defender"),
    Role("Left Center Back", "Central Defender", "LCB", "central_defender"),
    Role("Right Defensive Midfield", "Midfield", "RDM", "midfielder"),
    Role("Right Winger", "Wide Attacker", "RW", "wide_attacker"),
    Role("Left Defensive Midfield", "Midfield", "LDM", "midfielder"),
    Role("Center Forward", "Center Forward", "CF", "center_forward"),
    Role("Attacking Midfield", "Midfield", "AM", "midfielder"),
    Role("Left Winger", "Wide Attacker", "LW", "wide_attacker"),
)
HALF_LENGTH: float = 52.5
HALF_WIDTH: float = 34.0
GOAL_HALF_WIDTH: float = 3.66
PERIOD_SECONDS: tuple[float, float] = (198.0, 192.0)
PERIOD_CLOCK_MS: tuple[int, int] = (0, 180_000)
#: Home attacking direction per period (SkillCorner `home_team_side`).
HOME_TEAM_SIDE: tuple[str, str] = ("right_to_left", "left_to_right")
KICK_OFF: tuple[int, int] = (HOME, AWAY)
FIRST_FRAME: int = 10
PERIOD_GAP_FRAMES: int = 10
STEP_S: float = 0.02
TRACK_EVERY: int = 5
POSE_EVERY: int = 2
#: Goals the script lets each side score per period: (team, earliest second of the period).
GOAL_PLAN: dict[int, tuple[tuple[int, float], ...]] = {1: ((HOME, 50.0), (AWAY, 120.0)), 2: ((HOME, 45.0),)}
#: Thinning of calibrated event density (see the module docstring).
ENGAGEMENTS_PER_PERIOD: int = 13
CHAIN_PROBABILITY: float = 0.45
RUNS_PER_PERIOD: int = 8
SECONDS_PER_POSSESSION: float = 3.2
POSSESSION_STRETCH: float = 1.35
MIN_PHASE_S: float = 8.0
#: Camera footprint (a trapezoid seen from the near touchline) and pose radius around the ball.
CAMERA_NEAR_Y: float = -23.0
CAMERA_FAR_Y: float = 39.0
CAMERA_NEAR_HALF_X: float = 11.0
CAMERA_FAR_HALF_X: float = 26.0
CAMERA_LAG_S: float = 0.7
POSE_RADIUS_M: float = 8.5
ENGAGEMENT_POSE_S: tuple[float, float] = (3.0, 1.5)
DROPOUT_START: float = 0.006
#: Steering constants.
ARRIVE_S: float = 1.2
STEER_TAU_S: float = 0.6
TARGET_SMOOTH_S: float = 0.8
SEPARATION_M: float = 1.0
WANDER_SD_M: float = 1.3
WANDER_TAU_S: float = 4.0
QUANTILE_KEYS: tuple[str, ...] = ("p10", "p25", "p50", "p75", "p90", "p95", "p99")
JOINT_NAMES: tuple[str, ...] = (
    "midHip",
    "neck",
    "nose",
    "lHip",
    "lKnee",
    "lAnkle",
    "lHeel",
    "lBigToe",
    "lShoulder",
    "lElbow",
    "lWrist",
    "lEar",
    "rHip",
    "rKnee",
    "rAnkle",
    "rHeel",
    "rBigToe",
    "rShoulder",
    "rElbow",
    "rWrist",
    "rEar",
)
EXTREMITIES: tuple[str, ...] = ("lWrist", "rWrist", "lAnkle", "rAnkle", "lBigToe", "rBigToe", "lHeel", "rHeel")
OFF_BALL_ROLES: dict[str, tuple[str, ...]] = {
    "behind": ("Center Forward", "Right Winger", "Left Winger"),
    "run_ahead_of_the_ball": ("Center Forward", "Right Winger", "Left Winger", "Attacking Midfield"),
    "support": ("Right Defensive Midfield", "Left Defensive Midfield", "Attacking Midfield"),
    "coming_short": ("Center Forward", "Attacking Midfield", "Right Winger", "Left Winger"),
    "dropping_off": ("Center Forward", "Attacking Midfield"),
    "pulling_wide": ("Right Winger", "Left Winger", "Center Forward"),
    "overlap": ("Right Back", "Left Back"),
    "underlap": ("Right Back", "Left Back", "Right Defensive Midfield", "Left Defensive Midfield"),
    "cross_receiver": ("Center Forward", "Right Winger", "Left Winger", "Attacking Midfield"),
    "pulling_half_space": ("Attacking Midfield", "Right Winger", "Left Winger"),
}


# --------------------------------------------------------------------------- calibration access


def load_calibration(path: Path = CALIBRATION) -> dict[str, JsonValue]:
    """Read the committed calibration document.

    Args:
        path: the calibration JSON.

    Returns:
        The parsed document.

    Raises:
        ValueError: when the file does not hold a JSON object.
    """
    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("The calibration must be a JSON object")
    result: dict[str, JsonValue] = {}
    for key, value in data.items():
        result[str(key)] = value
    return result


def node(document: Mapping[str, JsonValue], *keys: str) -> dict[str, JsonValue]:
    """Return a nested mapping of the calibration.

    Args:
        document: the calibration or a part of it.
        *keys: the path to follow.

    Returns:
        The mapping at that path.

    Raises:
        KeyError: when the path does not lead to a mapping.
    """
    current: JsonValue = dict(document)
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            raise KeyError(".".join(keys))
        current = current[key]
    if not isinstance(current, dict):
        raise KeyError(".".join(keys))
    return current


def scalar(document: Mapping[str, JsonValue], *keys: str) -> float:
    """Return a numeric leaf of the calibration.

    Args:
        document: the calibration or a part of it.
        *keys: the path to follow; the last key names the number.

    Returns:
        The number as a float.

    Raises:
        KeyError: when the leaf is missing or not numeric.
    """
    parent: dict[str, JsonValue] = node(document, *keys[:-1])
    value: JsonValue = parent.get(keys[-1])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise KeyError(".".join(keys))
    return float(value)


def label_shares(document: Mapping[str, JsonValue], *keys: str) -> dict[str, float]:
    """Return a mapping of labels to shares.

    Args:
        document: the calibration or a part of it.
        *keys: the path to the share mapping.

    Returns:
        Shares by label (non-numeric entries are skipped).
    """
    result: dict[str, float] = {}
    for label, value in node(document, *keys).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            result[label] = float(value)
    return result


class Quantiles:
    """Piecewise-linear inverse distribution through the p10 to p99 quantiles, extended to the tails."""

    def __init__(self, mapping: Mapping[str, JsonValue], floor: float | None = 0.0) -> None:
        """Build the inverse distribution.

        Args:
            mapping: quantiles keyed `p10` ... `p99`.
            floor: lowest value allowed in the extended lower tail (`None` for no floor).

        Raises:
            ValueError: when fewer than two quantiles are given.
        """
        levels: list[float] = []
        values: list[float] = []
        for key in QUANTILE_KEYS:
            value: JsonValue = mapping.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                levels.append(int(key[1:]) / 100)
                values.append(float(value))
        if len(levels) < 2:
            raise ValueError("At least two quantiles are needed")
        slope_low: float = (values[1] - values[0]) / (levels[1] - levels[0])
        slope_high: float = (values[-1] - values[-2]) / (levels[-1] - levels[-2])
        low: float = values[0] - slope_low * levels[0]
        high: float = values[-1] + min(slope_high * (1 - levels[-1]), abs(values[-1]) * 0.25 + 1e-9)
        if floor is not None:
            low = max(floor, min(low, values[0]))
        self.levels: list[float] = [0.0, *levels, 1.0]
        self.values: list[float] = [low, *values, high]

    def at(self, level: float) -> float:
        """Value at a cumulative level.

        Args:
            level: cumulative probability in [0, 1].

        Returns:
            The interpolated value.
        """
        u: float = min(1.0, max(0.0, level))
        index: int = 1
        while index < len(self.levels) - 1 and self.levels[index] < u:
            index += 1
        lo: float = self.levels[index - 1]
        hi: float = self.levels[index]
        share: float = 0.0 if hi <= lo else (u - lo) / (hi - lo)
        return self.values[index - 1] + share * (self.values[index] - self.values[index - 1])

    def draw(self, rng: random.Random, low: float = 0.0, high: float = 1.0) -> float:
        """Draw a value, optionally from a band of cumulative levels.

        Args:
            rng: the seeded generator.
            low: lowest cumulative level.
            high: highest cumulative level.

        Returns:
            The drawn value.
        """
        return self.at(low + (high - low) * rng.random())


def weighted_choice(rng: random.Random, weights: Mapping[str, float]) -> str:
    """Choose a label in proportion to its weight.

    Args:
        rng: the seeded generator.
        weights: non-negative weights by label.

    Returns:
        The chosen label.
    """
    total: float = sum(max(0.0, w) for w in weights.values())
    pick: float = rng.random() * total
    label: str = next(iter(weights))
    for label, weight in weights.items():
        pick -= max(0.0, weight)
        if pick <= 0:
            return label
    return label


@dataclass(frozen=True)
class Movement:
    """Speed and acceleration limits of one movement group, derived from the calibration."""

    cruise_mps: float
    vmax_mps: float
    amax_mps2: float
    dmax_mps2: float


@dataclass(frozen=True)
class Params:
    """Every calibrated number the simulation uses."""

    movement: dict[str, Movement]
    anchors: dict[str, dict[str, tuple[float, float]]]
    shape: dict[str, tuple[float, float, float]]
    goalkeeper_x: float
    possession_s: Quantiles
    carry_share: float
    pass_completion: float
    pass_distance: Quantiles
    pass_speed_mps: float
    pass_distance_p50: float
    options_per_possession: float
    option_xthreat: Quantiles
    option_s: Quantiles
    engagement_s: Quantiles
    engagement_distance: Quantiles
    engagement_subtypes: dict[str, float]
    engagement_outcomes: dict[str, dict[str, float]]
    run_subtypes: dict[str, float]
    run_s: Quantiles
    run_speed: Quantiles
    phase_pairs: dict[str, str]
    joint_error: dict[str, Quantiles]
    segment: dict[str, Quantiles]
    lean_by_speed: tuple[tuple[float, float], ...]
    knee_by_speed: tuple[tuple[float, float], ...]

    @staticmethod
    def from_calibration(document: Mapping[str, JsonValue]) -> Params:
        """Translate the calibration document into simulation parameters.

        Args:
            document: the calibration document.

        Returns:
            The parameters.
        """
        movement: dict[str, Movement] = {}
        for group, entry in node(document, "kinematics").items():
            if not isinstance(entry, dict):
                continue
            speed: Quantiles = Quantiles(node(entry, "speed_mps"))
            accel: Quantiles = Quantiles(node(entry, "accel_mps2"))
            decel: Quantiles = Quantiles(node(entry, "decel_mps2"))
            movement[group] = Movement(
                cruise_mps=speed.at(0.9),
                vmax_mps=speed.at(0.99) * 1.32,
                amax_mps2=accel.at(0.99) * 1.05,
                dmax_mps2=decel.at(0.99) * 1.15,
            )
        anchors: dict[str, dict[str, tuple[float, float]]] = {}
        for state, entries in node(document, "formation", "anchors").items():
            if not isinstance(entries, dict):
                continue
            table: dict[str, tuple[float, float]] = {}
            for position, entry in entries.items():
                if not isinstance(entry, dict):
                    continue
                dx: float = scalar(entry, "dx_m")
                dy: float = scalar(entry, "dy_m")
                if position.endswith("Winger"):
                    # The pooled mean mixes inverted wingers; anchor half a standard deviation wider.
                    dy = math.copysign(abs(dy) + 0.5 * scalar(entry, "sd_y_m"), dy)
                table[position] = (dx, dy)
            anchors[state] = table
        shape: dict[str, tuple[float, float, float]] = {}
        for state in ("in_possession", "out_of_possession"):
            entry_shape: dict[str, JsonValue] = node(document, "formation", "shape", state)
            shape[state] = (
                scalar(entry_shape, "centroid_x_at_centre_m"),
                scalar(entry_shape, "centroid_x_per_ball_x"),
                scalar(entry_shape, "centroid_y_per_ball_y"),
            )
        possessions: dict[str, JsonValue] = node(document, "possessions")
        distance: Quantiles = Quantiles(node(possessions, "pass_distance_m"))
        flight: Quantiles = Quantiles(node(possessions, "pass_flight_s"))
        options: dict[str, JsonValue] = node(document, "passing_options")
        engagements: dict[str, JsonValue] = node(document, "engagements")
        outcomes: dict[str, dict[str, float]] = {}
        for subtype in node(engagements, "end_type_shares_by_subtype"):
            outcomes[subtype] = label_shares(engagements, "end_type_shares_by_subtype", subtype)
        runs: dict[str, JsonValue] = node(document, "off_ball_runs")
        pairs: dict[str, str] = {}
        for phase, entry_phase in node(document, "phases", "in_possession").items():
            if isinstance(entry_phase, dict) and isinstance(entry_phase.get("out_of_possession"), str):
                pairs[phase] = str(entry_phase["out_of_possession"])
        pose: dict[str, JsonValue] = node(document, "pose")
        joint_error: dict[str, Quantiles] = {}
        for joint, entry_joint in node(pose, "joint_p90_mae_cm").items():
            if isinstance(entry_joint, dict):
                joint_error[joint] = Quantiles(entry_joint, floor=1.0)
        segment: dict[str, Quantiles] = {}
        for name, entry_segment in node(pose, "segment_length_m").items():
            if isinstance(entry_segment, dict):
                segment[name] = Quantiles(entry_segment)
        lean: list[tuple[float, float]] = []
        knee: list[tuple[float, float]] = []
        posture: JsonValue = pose.get("posture_by_speed")
        for item in posture if isinstance(posture, list) else []:
            if not isinstance(item, dict):
                continue
            middle: float = (scalar(item, "speed_min_mps") + min(scalar(item, "speed_max_mps"), 9.0)) / 2
            lean.append((middle, scalar(item, "trunk_lean_deg_p50")))
            knee.append((middle, scalar(item, "knee_flexion_deg_p50")))
        return Params(
            movement=movement,
            anchors=anchors,
            shape=shape,
            goalkeeper_x=Quantiles(node(document, "formation", "goalkeeper_x_m"), floor=None).at(0.6),
            possession_s=Quantiles(node(possessions, "possession_duration_s")),
            carry_share=scalar(possessions, "carry_share"),
            pass_completion=scalar(possessions, "pass_completion"),
            pass_distance=distance,
            pass_speed_mps=distance.at(0.5) / max(0.3, flight.at(0.5)),
            pass_distance_p50=distance.at(0.5),
            options_per_possession=scalar(options, "options_per_possession"),
            option_xthreat=Quantiles(node(options, "xthreat")),
            option_s=Quantiles(node(options, "duration_s")),
            engagement_s=Quantiles(node(engagements, "duration_s")),
            engagement_distance=Quantiles(node(engagements, "start_distance_m")),
            engagement_subtypes=label_shares(engagements, "subtype_shares"),
            engagement_outcomes=outcomes,
            run_subtypes=label_shares(runs, "subtype_shares"),
            run_s=Quantiles(node(runs, "duration_s")),
            run_speed=Quantiles(node(runs, "speed_avg_mps")),
            phase_pairs=pairs,
            joint_error=joint_error,
            segment=segment,
            lean_by_speed=tuple(lean),
            knee_by_speed=tuple(knee),
        )


def interpolate(table: Sequence[tuple[float, float]], x: float) -> float:
    """Linear interpolation in a sorted `(x, y)` table, held constant beyond its ends.

    Args:
        table: sorted points.
        x: the abscissa.

    Returns:
        The interpolated ordinate (0 for an empty table).
    """
    if not table:
        return 0.0
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


# --------------------------------------------------------------------------- match model


def player(team: int, shirt: int) -> int:
    """Map an invented shirt to an identifier outside any real roster.

    Args:
        team: the invented team identifier.
        shirt: shirt number 1-11.

    Returns:
        The player identifier.
    """
    return team * 100 + shirt


def attack_sign(team: int, period: int) -> int:
    """Attacking direction of a team in a period.

    Args:
        team: `HOME` or `AWAY`.
        period: 1 or 2.

    Returns:
        +1 when the team attacks towards +x, otherwise -1.
    """
    home: int = 1 if HOME_TEAM_SIDE[period - 1] == "left_to_right" else -1
    return home if team == HOME else -home


def side_label(sign: int) -> str:
    """SkillCorner attacking-side label of a direction.

    Args:
        sign: +1 or -1.

    Returns:
        `left_to_right` or `right_to_left`.
    """
    return "left_to_right" if sign > 0 else "right_to_left"


def clamp(value: float, low: float, high: float) -> float:
    """Limit a value to an interval.

    Args:
        value: the value.
        low: lower bound.
        high: upper bound.

    Returns:
        The limited value.
    """
    return low if value < low else high if value > high else value


def wrap(angle: float) -> float:
    """Wrap an angle to [-pi, pi).

    Args:
        angle: radians.

    Returns:
        The wrapped angle.
    """
    return (angle + math.pi) % (2 * math.pi) - math.pi


@dataclass
class Body:
    """State of one simulated player."""

    pid: int
    team: int
    shirt: int
    role: Role
    move: Movement
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    facing: float = 0.0
    gait: float = 0.0
    wander_x: float = 0.0
    wander_y: float = 0.0
    target_x: float = 0.0
    target_y: float = 0.0
    cap: float = 0.0
    urgent: bool = False
    vmax: float = 7.0
    look_x: float = 0.0
    look_y: float = 0.0
    goal_x: float = 0.0
    goal_y: float = 0.0

    @property
    def speed(self) -> float:
        """Current speed in m/s."""
        return math.hypot(self.vx, self.vy)


@dataclass
class Event:
    """One Dynamic Events row while the match is simulated (times in seconds of the period)."""

    kind: str
    period: int
    start: float
    end: float
    pid: int
    team: int
    chain: int
    subtype: str | None = None
    carrier: int | None = None
    fields: dict[str, JsonValue] = field(default_factory=dict)


@dataclass
class Engagement:
    """A defender assigned to press the current carrier."""

    presser: Body
    subtype: str
    outcome: str
    distance: float
    duration: float
    event: Event | None = None
    chained: bool = False


@dataclass
class Run:
    """An off-ball run with its tracker."""

    runner: Body
    event: Event
    target_x: float
    target_y: float
    speed: float
    tracker: Body | None


@dataclass
class Flight:
    """A ball in flight between two points."""

    start: float
    end: float
    x0: float
    y0: float
    x1: float
    y1: float
    peak: float
    kind: str
    receiver: Body | None
    outcome: str


class Snapshot(NamedTuple):
    """The recorded state at one simulation step (10 Hz and 25 Hz outputs are cut from these)."""

    period: int
    step: int
    players: tuple[tuple[float, float, float, float, float, float], ...]
    ball: tuple[float, float, float]
    carrier: int | None
    group: int | None
    camera: tuple[float, float] | None
    phase: tuple[int, str] | None


@dataclass
class Simulation:
    """Everything the writers need: roster, recorded steps, events, phases and the score."""

    bodies: list[Body]
    snapshots: dict[int, list[Snapshot]]
    events: list[Event]
    phases: list[dict[str, JsonValue]]
    score: dict[int, int]
    steps: dict[int, int]
    first_frame: dict[int, int]
    pose_flags: dict[tuple[int, int, int], bool]
    quality: dict[int, float]


class Match:
    """The deterministic director, steering model and event log of one synthetic match."""

    def __init__(self, params: Params, seed: int = SEED) -> None:
        """Create both squads with individual limits.

        Args:
            params: calibrated parameters.
            seed: random seed.
        """
        self.p: Params = params
        self.rng: random.Random = random.Random(seed)
        self.bodies: list[Body] = []
        for team in (HOME, AWAY):
            for shirt, role in enumerate(ROLES, 1):
                move: Movement = params.movement[role.movement]
                body: Body = Body(pid=player(team, shirt), team=team, shirt=shirt, role=role, move=move, x=0.0, y=0.0)
                body.vmax = move.vmax_mps * self.rng.uniform(0.95, 1.05)
                self.bodies.append(body)
        self.by_id: dict[int, Body] = {b.pid: b for b in self.bodies}
        self.events: list[Event] = []
        self.score: dict[int, int] = {HOME: 0, AWAY: 0}
        self.snapshots: dict[int, list[Snapshot]] = {1: [], 2: []}
        self.period: int = 1
        self.t: float = 0.0
        self.chain: int = 0
        self.shot_chains: dict[int, bool] = {}
        self.reset_period_state()

    # ----------------------------------------------------------------- state helpers

    def reset_period_state(self) -> None:
        """Clear the director state at the start of a period."""
        self.state: str = "dead"
        self.carrier: Body | None = None
        self.team: int | None = None
        self.possession: Event | None = None
        self.release_at: float = 0.0
        self.carry_angle: float = 0.0
        self.carry_speed: float = 0.0
        self.flight: Flight | None = None
        self.loose_until: float = 0.0
        self.dead_until: float = 0.0
        self.restart: tuple[str, int, Body, float, float] | None = None
        self.camera_off_until: float = -1.0
        self.camera_x: float = 0.0
        self.engagement: Engagement | None = None
        self.previous_engaged: bool = False
        self.runs: list[Run] = []
        self.lost_at: dict[int, float] = {HOME: -99.0, AWAY: -99.0}
        self.restart_kind: str = "kick_off"
        self.restart_time: float = 0.0
        self.direct_until: float = -1.0
        self.goals_due: list[tuple[int, float]] = list(GOAL_PLAN.get(self.period, ()))
        self.loose_x: float = 0.0
        self.loose_y: float = 0.0

    def sign(self, team: int) -> int:
        """Attacking direction of a team in the current period."""
        return attack_sign(team, self.period)

    def squad(self, team: int) -> list[Body]:
        """The eleven players of a team."""
        return [b for b in self.bodies if b.team == team]

    def opponents(self, team: int) -> list[Body]:
        """The eleven players of the other team."""
        return [b for b in self.bodies if b.team != team]

    def goalkeeper(self, team: int) -> Body:
        """The goalkeeper of a team."""
        return self.by_id[player(team, 1)]

    def role(self, team: int, position: str) -> Body:
        """The player of a team in a position."""
        return next(b for b in self.squad(team) if b.role.position == position)

    def ball_position(self) -> tuple[float, float, float]:
        """Current ball position (x, y, z)."""
        if self.state == "held" and self.carrier is not None:
            c: Body = self.carrier
            angle: float = math.atan2(c.vy, c.vx) if c.speed > 0.4 else c.facing
            return c.x + 0.45 * math.cos(angle), c.y + 0.45 * math.sin(angle), 0.11
        if self.state == "flight" and self.flight is not None:
            f: Flight = self.flight
            u: float = clamp((self.t - f.start) / max(1e-6, f.end - f.start), 0.0, 1.0)
            return (
                f.x0 + u * (f.x1 - f.x0),
                f.y0 + u * (f.y1 - f.y0),
                0.11 + f.peak * math.sin(math.pi * u) + (0.0 if f.kind != "shot" else 0.4 * u),
            )
        return self.loose_x, self.loose_y, 0.11

    # ----------------------------------------------------------------- possession and events

    def open_possession(self, body: Body, restart: bool = False) -> None:
        """Give the ball to a player and open a player_possession event.

        Args:
            body: the new carrier.
            restart: whether the possession restarts play (no engagement is assigned).
        """
        if self.team != body.team:
            self.chain += 1
            if self.team is not None:
                self.lost_at[self.team] = self.t
            self.team = body.team
            self.previous_engaged = False
        self.state = "held"
        self.carrier = body
        self.flight = None
        duration: float = POSSESSION_STRETCH * max(0.35, self.p.possession_s.draw(self.rng)) + 0.25
        carry: bool = self.rng.random() < self.p.carry_share
        if body.role.position == "Goalkeeper":
            duration = max(duration, 1.6)
            carry = False
        if restart:
            duration = self.rng.uniform(1.0, 1.8)
            carry = False
        if self.due(body.team) and body.role.position != "Goalkeeper" and not restart:
            carry = True
        self.carry_speed = self.rng.uniform(3.2, 5.4) if carry else self.rng.uniform(0.6, 1.4)
        if carry:
            duration = max(duration, self.rng.uniform(1.6, 3.2))
        self.release_at = self.t + duration
        self.carry_angle = self.rng.gauss(0.0, 0.25 if self.due(body.team) else 0.5)
        self.possession = Event(
            "player_possession", self.period, self.t, self.t, body.pid, body.team, self.chain, carrier=body.pid
        )
        self.possession.fields["carry"] = carry
        self.events.append(self.possession)
        self.engagement = None
        chained: bool = self.previous_engaged and self.rng.random() < CHAIN_PROBABILITY
        remaining: float = max(1.0, (PERIOD_SECONDS[self.period - 1] - self.t) / SECONDS_PER_POSSESSION)
        started: int = self.count("on_ball_engagement")
        chance: float = clamp((ENGAGEMENTS_PER_PERIOD - started) / remaining, 0.0, 0.9)
        eligible: bool = not restart and body.role.position != "Goalkeeper" and started < ENGAGEMENTS_PER_PERIOD
        if eligible and (chained or self.rng.random() < chance):
            self.assign_presser(body, chained)
        self.previous_engaged = self.engagement is not None

    def assign_presser(self, carrier: Body, chained: bool) -> None:
        """Choose the nearest outfield opponent to press the carrier and plan the outcome.

        Args:
            carrier: the player on the ball.
            chained: whether the press continues a pressing chain.
        """
        candidates: list[Body] = [b for b in self.opponents(carrier.team) if b.role.position != "Goalkeeper"]
        presser: Body = min(candidates, key=lambda b: math.hypot(b.x - carrier.x, b.y - carrier.y))
        gap: float = math.hypot(presser.x - carrier.x, presser.y - carrier.y)
        if gap > 18.0:
            return
        s: int = self.sign(presser.team)
        ball_ax: float = s * carrier.x
        presser_ax: float = s * presser.x
        subtype: str
        if self.t - self.lost_at[presser.team] < 4.0:
            subtype = "counter_press"
        elif presser_ax > ball_ax + 2.0:
            subtype = "recovery_press"
        elif ball_ax > 12.0:
            subtype = "pressing"
        else:
            weights: dict[str, float] = {
                k: v for k, v in self.p.engagement_subtypes.items() if k in ("pressure", "other", "pressing")
            }
            subtype = weighted_choice(self.rng, weights)
        outcome: str = weighted_choice(self.rng, self.p.engagement_outcomes.get(subtype, {"none": 1.0}))
        distance: float = min(9.2, max(2.5, self.p.engagement_distance.draw(self.rng)))
        self.engagement = Engagement(
            presser=presser,
            subtype=subtype,
            outcome=outcome,
            distance=distance,
            duration=max(0.4, self.p.engagement_s.draw(self.rng, 0.15, 0.95)),
            chained=chained,
        )
        self.release_at = max(self.release_at, self.t + 1.2)

    def close_possession(self, end_type: str, **fields: JsonValue) -> None:
        """Close the current player possession and its engagement.

        Args:
            end_type: SkillCorner end type of the possession.
            **fields: further columns of the possession row.
        """
        if self.possession is not None:
            self.possession.end = self.t
            self.possession.fields["end_type"] = end_type
            self.possession.fields.update(fields)
        self.close_engagement("")
        self.possession = None

    def close_engagement(self, end_type: str) -> None:
        """Close the open engagement event, if any.

        Args:
            end_type: realised outcome ("" when nothing happened).
        """
        engagement: Engagement | None = self.engagement
        if engagement is not None and engagement.event is not None and engagement.event.end <= engagement.event.start:
            engagement.event.end = max(self.t, engagement.event.start + 0.3)
            if end_type:
                engagement.event.fields["end_type"] = end_type
        self.engagement = None

    def start_engagement_event(self, engagement: Engagement, carrier: Body) -> None:
        """Open the on_ball_engagement row when the presser closes in.

        Args:
            engagement: the planned press.
            carrier: the player on the ball.
        """
        gap: float = math.hypot(engagement.presser.x - carrier.x, engagement.presser.y - carrier.y)
        event: Event = Event(
            "on_ball_engagement",
            self.period,
            self.t,
            self.t,
            engagement.presser.pid,
            engagement.presser.team,
            self.chain,
            subtype=engagement.subtype,
            carrier=carrier.pid,
        )
        event.fields["interplayer_distance_start"] = round(gap, 2)
        event.fields["pressing_chain"] = engagement.chained
        if engagement.chained:
            for previous in reversed(self.events):
                if previous.kind == "on_ball_engagement" and previous.chain == self.chain:
                    previous.fields["pressing_chain"] = True
                    break
        engagement.event = event
        self.events.append(event)

    def option_threat(self, body: Body) -> float:
        """SkillCorner-like xthreat of a passing option at its location, on the calibrated distribution.

        Args:
            body: the option.

        Returns:
            The xthreat value.
        """
        s: int = self.sign(body.team)
        ax: float = s * body.x
        ay: float = s * body.y
        level: float = 1 / (1 + math.exp(-(ax - 18.0) / 9.0)) * (1 - min(1.0, abs(ay) / 40.0) ** 2)
        level = clamp(level + self.rng.gauss(0.0, 0.06), 0.01, 0.995)
        return round(self.p.option_xthreat.at(level), 5)

    def pass_candidates(self, carrier: Body) -> list[tuple[Body, float]]:
        """Teammates with a pass score (distance, progress, openness and runs).

        Args:
            carrier: the passer.

        Returns:
            Candidates with positive scores.
        """
        s: int = self.sign(carrier.team)
        running: set[int] = {r.runner.pid for r in self.runs}
        due: bool = self.due(carrier.team)
        result: list[tuple[Body, float]] = []
        for mate in self.squad(carrier.team):
            if mate is carrier:
                continue
            distance: float = math.hypot(mate.x - carrier.x, mate.y - carrier.y)
            if distance < 5.0 or distance > 48.0:
                continue
            if mate.role.position == "Goalkeeper" and s * carrier.x > -25.0:
                continue
            progress: float = s * (mate.x - carrier.x)
            open_m: float = min(math.hypot(o.x - mate.x, o.y - mate.y) for o in self.opponents(carrier.team))
            score: float = math.exp(-(((distance - self.p.pass_distance_p50) / 13.0) ** 2))
            score *= 0.35 + 1 / (1 + math.exp(-progress / (5.0 if due else 8.0)))
            score *= min(1.0, open_m / 5.0) + 0.05
            if mate.pid in running:
                score *= 2.2
            result.append((mate, score))
        return result

    def emit_options(self, carrier: Body, target: Body | None, completed: bool) -> None:
        """Write passing_option rows for the current possession.

        Args:
            carrier: the player on the ball.
            target: the targeted teammate, if any.
            completed: whether the pass to the target was received.
        """
        if self.possession is None:
            return
        candidates: list[tuple[Body, float]] = sorted(self.pass_candidates(carrier), key=lambda c: -c[1])
        count: int = max(1, min(4, round(self.p.options_per_possession + self.rng.gauss(0.0, 0.9))))
        chosen: list[Body] = [mate for mate, _ in candidates[:count]]
        if target is not None and target not in chosen:
            chosen = [target, *chosen[: count - 1]]
        start: float = self.possession.start
        for mate in chosen:
            span: float = min(self.t - start, max(0.0, self.p.option_s.draw(self.rng)))
            option: Event = Event(
                "passing_option",
                self.period,
                self.t - span,
                self.t,
                mate.pid,
                mate.team,
                self.chain,
                carrier=carrier.pid,
            )
            threat: float = self.option_threat(mate)
            option.fields.update(
                xthreat=threat,
                targeted=mate is target,
                received=mate is target and completed,
                dangerous=threat > 0.02,
                xpass_completion=round(
                    clamp(0.95 - 0.006 * math.hypot(mate.x - carrier.x, mate.y - carrier.y), 0.3, 0.97), 3
                ),
            )
            self.events.append(option)
            if mate is target:
                self.possession.fields["player_targeted_xthreat"] = threat
        self.possession.fields["n_passing_options"] = len(chosen)

    def release(self) -> None:
        """End the possession with a shot, a pass or a foul, as planned and as the position allows."""
        carrier: Body | None = self.carrier
        if carrier is None:
            return
        s: int = self.sign(carrier.team)
        ax: float = s * carrier.x
        ay: float = s * carrier.y
        engaged: Engagement | None = self.engagement
        started: bool = engaged is not None and engaged.event is not None
        if engaged is not None and started and engaged.outcome == "foul_committed":
            self.close_engagement("foul_committed")
            self.close_possession("foul_suffered")
            self.stop("free_kick", carrier.team, carrier, carrier.x, carrier.y, 4.0, camera_off=3.0)
            return
        due: bool = self.due(carrier.team)
        in_zone: bool = (ax > 22.0 and abs(ay) < 26.0) if due else (ax > 25.0 and abs(ay) < 22.0)
        if in_zone and self.rng.random() < (0.9 if due else 0.5):
            self.shoot(carrier, due)
            return
        self.pass_ball(carrier, engaged if started else None)

    def shoot(self, carrier: Body, due: bool) -> None:
        """Shoot at goal; the goal plan decides whether it scores.

        Args:
            carrier: the shooter.
            due: whether the shooter's side has a planned goal pending.
        """
        s: int = self.sign(carrier.team)
        outcome: str = "goal" if due else ("saved" if self.rng.random() < 0.55 else "missed")
        aim_y: float = self.rng.uniform(-2.6, 2.6)
        end_x: float = s * (HALF_LENGTH + 0.8)
        if outcome == "missed":
            aim_y = math.copysign(
                self.rng.uniform(GOAL_HALF_WIDTH + 0.8, GOAL_HALF_WIDTH + 4.0), self.rng.uniform(-1, 1)
            )
        if outcome == "saved":
            end_x = s * (HALF_LENGTH - 0.9)
        distance: float = math.hypot(end_x - carrier.x, aim_y * s - carrier.y)
        x0, y0, _ = self.ball_position()
        self.flight = Flight(
            self.t,
            self.t + distance / 21.0,
            x0,
            y0,
            end_x,
            s * aim_y,
            0.6,
            "shot",
            self.goalkeeper(self.other(carrier.team)) if outcome == "saved" else None,
            outcome,
        )
        if outcome == "goal":
            scored: tuple[int, float] = next(g for g in self.goals_due if g[0] == carrier.team and self.t >= g[1])
            self.goals_due.remove(scored)
        self.emit_options(carrier, None, False)
        self.close_possession("shot", lead_to_goal=outcome == "goal", shot_outcome=outcome)
        self.state = "flight"
        self.carrier = None

    def other(self, team: int) -> int:
        """The opposing team."""
        return AWAY if team == HOME else HOME

    def count(self, kind: str) -> int:
        """Events of a kind already opened in the current period."""
        return sum(1 for e in self.events if e.kind == kind and e.period == self.period)

    def due(self, team: int) -> bool:
        """Whether the goal plan has a goal pending for a team at this time."""
        return any(side == team and self.t >= when for side, when in self.goals_due)

    def pass_ball(self, carrier: Body, engaged: Engagement | None) -> None:
        """Play a pass. It may be intercepted or go loose, which realises a planned engagement outcome.

        Args:
            carrier: the passer.
            engaged: the started engagement on the passer, if any.
        """
        candidates: list[tuple[Body, float]] = self.pass_candidates(carrier)
        if not candidates:
            candidates = [
                (b, 1.0) for b in self.squad(carrier.team) if b is not carrier and b.role.position != "Goalkeeper"
            ]
        weights: dict[str, float] = {str(b.pid): score for b, score in candidates}
        target: Body = self.by_id[int(weighted_choice(self.rng, weights))]
        distance: float = math.hypot(target.x - carrier.x, target.y - carrier.y)
        speed: float = self.p.pass_speed_mps * math.sqrt(max(0.3, distance / self.p.pass_distance_p50))
        flight_s: float = distance / speed
        lead: float = 0.6 * flight_s
        end_x: float = clamp(target.x + target.vx * lead, -HALF_LENGTH + 1, HALF_LENGTH - 1)
        end_y: float = clamp(target.y + target.vy * lead, -HALF_WIDTH + 1, HALF_WIDTH - 1)
        open_m: float = min(math.hypot(o.x - end_x, o.y - end_y) for o in self.opponents(carrier.team))
        success: float = self.p.pass_completion + 0.08 - 0.004 * max(0.0, distance - 15.0)
        success *= min(1.0, 0.6 + open_m / 10.0)
        forced: str = ""
        if engaged is not None and engaged.outcome in ("indirect_regain", "indirect_disruption", "direct_disruption"):
            forced = engaged.outcome
        if engaged is not None and engaged.outcome == "direct_regain":
            success *= 0.75
        if self.due(self.other(carrier.team)):
            success -= 0.15
        completed: bool = not forced and self.rng.random() < success
        x0, y0, _ = self.ball_position()
        s: int = self.sign(carrier.team)
        if s * (end_x - carrier.x) > 28.0:
            self.direct_until = self.t + flight_s + 2.5
        peak: float = 0.15 if distance < 24.0 else min(8.0, 0.13 * distance)
        receiver: Body = target
        outcome: str = "successful"
        if not completed:
            outcome = "unsuccessful"
            interceptor: Body | None = None
            best: float = 9.0
            end_u: float = 0.9
            for o in self.opponents(carrier.team):
                if o.role.position == "Goalkeeper" and abs(o.x) < 40:
                    continue
                u_line: float = clamp(
                    ((o.x - x0) * (end_x - x0) + (o.y - y0) * (end_y - y0)) / max(1e-6, distance**2), 0.3, 0.95
                )
                gap: float = math.hypot(x0 + u_line * (end_x - x0) - o.x, y0 + u_line * (end_y - y0) - o.y)
                if gap < best:
                    best = gap
                    interceptor = o
                    end_u: float = u_line
            if interceptor is not None and not forced.endswith("disruption"):
                end_x = x0 + end_u * (end_x - x0)
                end_y = y0 + end_u * (end_y - y0)
                flight_s *= end_u
                receiver = interceptor
            else:
                angle: float = math.atan2(end_y - y0, end_x - x0) + self.rng.uniform(-0.6, 0.6)
                end_x = clamp(end_x + 5.0 * math.cos(angle), -HALF_LENGTH + 2, HALF_LENGTH - 2)
                end_y = clamp(end_y + 5.0 * math.sin(angle), -HALF_WIDTH + 2, HALF_WIDTH - 2)
                receiver = target
                outcome = "loose"
        if engaged is not None and forced:
            self.close_engagement(forced)
        self.emit_options(carrier, target, completed)
        self.close_possession(
            "pass",
            pass_outcome="successful" if completed else "unsuccessful",
            player_targeted_id=target.pid,
            pass_distance=round(distance, 2),
            target_x_pass=round(target.x, 2),
            target_y_pass=round(target.y, 2),
            target_x_reception=round(end_x, 2),
            target_y_reception=round(end_y, 2),
        )
        self.flight = Flight(
            self.t, self.t + max(0.25, flight_s), x0, y0, end_x, end_y, peak, "pass", receiver, outcome
        )
        self.state = "flight"
        self.carrier = None
        for run in self.runs:
            if run.runner is target:
                run.event.fields["targeted"] = True

    def arrive(self) -> None:
        """Resolve a ball that reaches the end of its flight."""
        flight: Flight | None = self.flight
        if flight is None:
            return
        self.loose_x, self.loose_y = flight.x1, flight.y1
        if flight.kind == "shot":
            shooter_team: int = self.team if self.team is not None else HOME
            if flight.outcome == "goal":
                self.score[shooter_team] += 1
                self.mark_chain_shot(goal=True)
                self.stop(
                    "kick_off",
                    self.other(shooter_team),
                    self.role(self.other(shooter_team), "Center Forward"),
                    0.0,
                    0.0,
                    12.0,
                    camera_off=11.0,
                )
            elif flight.outcome == "saved" and flight.receiver is not None:
                self.mark_chain_shot(goal=False)
                self.restart_kind = "save"
                self.open_possession(flight.receiver, restart=True)
                self.release_at = self.t + 2.4
            else:
                self.mark_chain_shot(goal=False)
                keeper: Body = self.goalkeeper(self.other(shooter_team))
                s: int = self.sign(keeper.team)
                self.stop(
                    "goal_kick", keeper.team, keeper, -s * 47.0, self.rng.choice((-6.0, 6.0)), 7.0, camera_off=5.0
                )
            return
        receiver: Body | None = flight.receiver
        if flight.outcome == "loose" or receiver is None:
            self.state = "loose"
            self.loose_until = self.t + 3.0
            self.flight = None
            return
        if math.hypot(receiver.x - flight.x1, receiver.y - flight.y1) > 3.0:
            self.state = "loose"
            self.loose_until = self.t + 3.0
            self.flight = None
            return
        for run in self.runs:
            if run.runner is receiver:
                run.event.fields["received"] = True
        self.open_possession(receiver)

    def mark_chain_shot(self, goal: bool) -> None:
        """Remember that the current team possession produced a shot.

        Args:
            goal: whether the shot scored.
        """
        self.shot_chains[self.chain] = self.shot_chains.get(self.chain, False) or goal

    def stop(self, kind: str, team: int, taker: Body, x: float, y: float, seconds: float, camera_off: float) -> None:
        """Stop play and schedule a restart.

        Args:
            kind: restart kind (`kick_off`, `goal_kick` or `free_kick`).
            team: the side that restarts.
            taker: the player who restarts.
            x: restart x.
            y: restart y.
            seconds: minimum stoppage.
            camera_off: seconds the broadcast shows a replay.
        """
        if self.possession is not None:
            self.close_possession("")
        for run in self.runs:
            run.event.end = max(run.event.start + 0.5, self.t)
        self.runs = []
        self.state = "dead"
        self.carrier = None
        self.flight = None
        self.restart = (kind, team, taker, x, y)
        self.dead_until = self.t + seconds
        self.camera_off_until = self.t + camera_off
        self.loose_x, self.loose_y = x, y

    def do_restart(self) -> None:
        """Hand the ball to the restart taker once the stoppage is over."""
        if self.restart is None:
            return
        kind, team, taker, x, y = self.restart
        if math.hypot(taker.x - x, taker.y - y) > 1.5 and self.t < self.dead_until + 6.0:
            return
        self.restart = None
        self.restart_kind = kind
        self.restart_time = self.t
        if self.team != team:
            self.team = None
        self.open_possession(taker, restart=True)

    # ----------------------------------------------------------------- runs

    def maybe_start_run(self) -> None:
        """Start an off-ball run for the team in possession at the calibrated mix."""
        if self.carrier is None or self.runs:
            return
        remaining: float = max(5.0, 0.8 * (PERIOD_SECONDS[self.period - 1] - self.t))
        if self.rng.random() > (RUNS_PER_PERIOD - self.count("off_ball_run")) / remaining * STEP_S:
            return
        team: int = self.carrier.team
        s: int = self.sign(team)
        ball_ax: float = s * self.carrier.x
        weights: dict[str, float] = dict(self.p.run_subtypes)
        if ball_ax < 15.0:
            weights["cross_receiver"] = 0.0
        if ball_ax > 30.0:
            weights["behind"] = weights.get("behind", 0.0) * 0.3
        subtype: str = weighted_choice(self.rng, weights)
        options: list[Body] = [
            b for b in self.squad(team) if b.role.position in OFF_BALL_ROLES.get(subtype, ()) and b is not self.carrier
        ]
        if not options:
            return
        runner: Body = self.rng.choice(options)
        ax: float = s * runner.x
        ay: float = s * runner.y
        line: float = max(s * d.x for d in self.opponents(team) if d.role.position != "Goalkeeper")
        side: float = 1.0 if ay >= 0 else -1.0
        targets: dict[str, tuple[float, float]] = {
            "behind": (min(45.0, max(line + 7.0, ax + 12.0)), ay * 0.8),
            "run_ahead_of_the_ball": (min(44.0, ax + 13.0), ay),
            "support": (ball_ax - 6.0, s * self.carrier.y + side * 9.0),
            "coming_short": ((ax + ball_ax) / 2, (ay + s * self.carrier.y) / 2),
            "dropping_off": (ax - 9.0, ay * 0.7),
            "pulling_wide": (ax + 3.0, side * 29.0),
            "overlap": (min(42.0, ball_ax + 14.0), side * 28.0),
            "underlap": (min(40.0, ball_ax + 11.0), side * 13.0),
            "cross_receiver": (44.0, self.rng.uniform(-6.0, 6.0)),
            "pulling_half_space": (ax + 6.0, side * 15.0),
        }
        tx, ty = targets[subtype]
        duration: float = clamp(self.p.run_s.draw(self.rng, 0.2, 0.95), 1.2, 5.0)
        distance: float = math.hypot(tx - ax, ty - ay)
        speed: float = clamp(max(self.p.run_speed.draw(self.rng), distance / duration), 4.5, runner.vmax)
        if subtype in ("behind", "run_ahead_of_the_ball", "overlap"):
            speed = max(speed, min(runner.vmax, 7.6))
        event: Event = Event(
            "off_ball_run",
            self.period,
            self.t,
            self.t + duration,
            runner.pid,
            team,
            self.chain,
            subtype=subtype,
            carrier=self.carrier.pid,
        )
        event.fields.update(targeted=False, received=False)
        self.events.append(event)
        tracker: Body | None = min(
            (d for d in self.opponents(team) if d.role.position != "Goalkeeper"),
            key=lambda d: math.hypot(d.x - runner.x, d.y - runner.y),
        )
        self.runs.append(Run(runner, event, s * clamp(tx, -50.0, 50.0), s * clamp(ty, -32.5, 32.5), speed, tracker))

    def update_runs(self) -> None:
        """Close runs that ended or whose runner received the ball."""
        kept: list[Run] = []
        for run in self.runs:
            if self.t >= run.event.end or run.runner is self.carrier:
                run.event.end = self.t
            else:
                kept.append(run)
        self.runs = kept

    # ----------------------------------------------------------------- director

    def direct(self) -> None:
        """Advance the scripted state machine by one step."""
        if self.state == "held" and self.carrier is not None:
            carrier: Body = self.carrier
            engagement: Engagement | None = self.engagement
            if engagement is not None:
                gap: float = math.hypot(engagement.presser.x - carrier.x, engagement.presser.y - carrier.y)
                if engagement.event is None and gap <= engagement.distance:
                    self.start_engagement_event(engagement, carrier)
                    self.release_at = max(self.release_at, self.t + min(engagement.duration, 2.5))
                elif (
                    engagement.event is not None
                    and engagement.outcome == "direct_regain"
                    and gap <= 1.6
                    and self.t - engagement.event.start >= 0.4
                ):
                    presser: Body = engagement.presser
                    self.close_engagement("direct_regain")
                    self.close_possession("possession_loss")
                    self.open_possession(presser)
                    return
            if self.t >= self.release_at:
                self.release()
            else:
                self.maybe_start_run()
        elif self.state == "flight" and self.flight is not None:
            if self.t >= self.flight.end:
                self.arrive()
        elif self.state == "loose":
            nearest: Body = min(self.bodies, key=lambda b: math.hypot(b.x - self.loose_x, b.y - self.loose_y))
            if math.hypot(nearest.x - self.loose_x, nearest.y - self.loose_y) < 1.0 or self.t > self.loose_until:
                self.open_possession(nearest)
        elif self.state == "dead" and self.t >= self.dead_until:
            self.do_restart()
        self.update_runs()

    def phase_now(self) -> tuple[int, str] | None:
        """The team in possession and its in-possession phase type, or `None` while the ball is dead."""
        if self.state == "dead" or self.team is None:
            return None
        team: int = self.team
        s: int = self.sign(team)
        bx, _, _ = self.ball_position()
        ax: float = s * bx
        if self.state == "loose":
            return team, "chaotic"
        if self.t - self.restart_time < 5.0 and self.restart_kind in ("kick_off", "goal_kick", "free_kick"):
            return team, "set_play"
        if self.t - self.lost_at[self.other(team)] < 6.0:
            carrier: Body | None = self.carrier
            forward: float = s * carrier.vx if carrier is not None else 0.0
            if forward > 4.5 and -15.0 < ax < 25.0:
                return team, "quick_break"
        if self.t < self.direct_until:
            return team, "direct"
        if ax < -17.5:
            return team, "build_up"
        if ax < 17.5:
            return team, "create"
        return team, "finish"

    # ----------------------------------------------------------------- steering

    def formation_targets(self) -> None:
        """Set every player's target from role anchors around a centroid that follows the ball."""
        bx, by, _ = self.ball_position()
        dead: bool = self.state == "dead"
        for body in self.bodies:
            s: int = self.sign(body.team)
            in_possession: bool = self.team == body.team and not dead
            state: str = "in_possession" if in_possession else "out_of_possession"
            intercept, slope_x, slope_y = self.p.shape[state]
            ball_ax: float = s * bx
            ball_ay: float = s * by
            cx: float = clamp(intercept + slope_x * ball_ax, -28.0, 26.0)
            cy: float = slope_y * ball_ay
            body.wander_x += (-body.wander_x / WANDER_TAU_S) * STEP_S + WANDER_SD_M * math.sqrt(
                2 * STEP_S / WANDER_TAU_S
            ) * self.rng.gauss(0.0, 1.0)
            body.wander_y += (-body.wander_y / WANDER_TAU_S) * STEP_S + WANDER_SD_M * math.sqrt(
                2 * STEP_S / WANDER_TAU_S
            ) * self.rng.gauss(0.0, 1.0)
            if body.role.position == "Goalkeeper":
                depth: float = clamp(-HALF_LENGTH + 2.0 + 0.12 * (ball_ax + HALF_LENGTH), -51.0, self.p.goalkeeper_x)
                ax, ay = depth, clamp(0.2 * ball_ay, -5.0, 5.0)
            elif dead and self.restart is not None and self.restart[0] == "kick_off":
                dx, dy = self.p.anchors["out_of_possession"][body.role.position]
                ax, ay = min(-1.5, -14.0 + dx * 0.9), dy * 1.1
            else:
                dx, dy = self.p.anchors[state][body.role.position]
                ax, ay = cx + dx + body.wander_x, cy + dy + body.wander_y
            ax = clamp(ax, -51.0, 50.0)
            ay = clamp(ay, -33.0, 33.0)
            body.target_x, body.target_y = s * ax, s * ay
            behind: float = math.hypot(body.target_x - body.x, body.target_y - body.y)
            hurry: float = clamp((behind - 6.0) / 10.0, 0.0, 1.0)
            body.cap = 2.4 if dead else body.move.cruise_mps + hurry * (0.9 * body.vmax - body.move.cruise_mps)
            body.urgent = False
            body.look_x, body.look_y = bx, by

    def special_targets(self) -> None:
        """Override targets for the carrier, receivers, pressers, runners, trackers and restarts."""
        bx, by, _ = self.ball_position()
        if self.state == "dead" and self.restart is not None:
            _, _, taker, x, y = self.restart
            taker.target_x, taker.target_y, taker.cap = x, y, 4.5
            return
        if self.state == "held" and self.carrier is not None:
            carrier: Body = self.carrier
            s: int = self.sign(carrier.team)
            self.carry_angle += self.rng.gauss(0.0, 0.05)
            if self.rng.random() < 0.004 and carrier.speed > 3.0:
                self.carry_angle += self.rng.choice((-1.1, 1.1))
            self.carry_angle = clamp(self.carry_angle, -1.3, 1.3)
            if abs(carrier.y) > 28.0:
                self.carry_angle *= 0.9
            heading: float = (0.0 if s > 0 else math.pi) + s * self.carry_angle
            ahead: float = 6.0
            carrier.target_x = clamp(carrier.x + ahead * math.cos(heading), -50.0, 50.0)
            carrier.target_y = clamp(carrier.y + ahead * math.sin(heading), -32.5, 32.5)
            carrier.cap = self.carry_speed
            carrier.look_x, carrier.look_y = s * HALF_LENGTH, 0.0
            engagement: Engagement | None = self.engagement
            if engagement is not None:
                presser: Body = engagement.presser
                own_goal_x: float = -self.sign(presser.team) * HALF_LENGTH
                gx: float = own_goal_x - carrier.x
                norm: float = math.hypot(gx, carrier.y) or 1.0
                offset: float = 1.2
                presser.target_x = carrier.x + carrier.vx * 0.35 + offset * gx / norm
                presser.target_y = carrier.y + carrier.vy * 0.35 - offset * carrier.y / norm
                presser.cap = presser.vmax * (
                    0.95 if engagement.subtype in ("recovery_press", "counter_press") else 0.85
                )
                presser.urgent = True
                presser.look_x, presser.look_y = carrier.x, carrier.y
        if self.state == "flight" and self.flight is not None and self.flight.receiver is not None:
            receiver: Body = self.flight.receiver
            receiver.target_x, receiver.target_y = self.flight.x1, self.flight.y1
            receiver.cap = max(receiver.move.cruise_mps, 5.5)
            receiver.urgent = True
        if self.state == "loose":
            for team in (HOME, AWAY):
                chaser: Body = min(self.squad(team), key=lambda b: math.hypot(b.x - self.loose_x, b.y - self.loose_y))
                chaser.target_x, chaser.target_y = self.loose_x, self.loose_y
                chaser.cap = chaser.vmax * 0.9
                chaser.urgent = True
        for run in self.runs:
            run.runner.target_x, run.runner.target_y = run.target_x, run.target_y
            run.runner.cap = run.speed
            run.runner.urgent = True
            tracker: Body | None = run.tracker
            if tracker is not None and (self.engagement is None or tracker is not self.engagement.presser):
                goal_x: float = -self.sign(tracker.team) * HALF_LENGTH
                tracker.target_x = run.runner.x + 1.8 * (1 if goal_x > run.runner.x else -1)
                tracker.target_y = run.runner.y
                tracker.cap = tracker.vmax * 0.92
                tracker.urgent = True

    def physics(self) -> None:
        """Advance every player by one step under speed and acceleration limits, then keep them apart."""
        for body in self.bodies:
            if body.urgent:
                body.goal_x, body.goal_y = body.target_x, body.target_y
            else:
                body.goal_x += (body.target_x - body.goal_x) * min(1.0, STEP_S / TARGET_SMOOTH_S)
                body.goal_y += (body.target_y - body.goal_y) * min(1.0, STEP_S / TARGET_SMOOTH_S)
            dx: float = body.goal_x - body.x
            dy: float = body.goal_y - body.y
            distance: float = math.hypot(dx, dy)
            want: float = min(body.cap, distance / ARRIVE_S, body.vmax)
            wx: float = dx / distance * want if distance > 1e-6 else 0.0
            wy: float = dy / distance * want if distance > 1e-6 else 0.0
            ax: float = (wx - body.vx) / STEER_TAU_S
            ay: float = (wy - body.vy) / STEER_TAU_S
            limit: float = body.move.amax_mps2 if want >= body.speed else body.move.dmax_mps2
            if body.urgent:
                limit *= 1.35
            size: float = math.hypot(ax, ay)
            if size > limit:
                ax, ay = ax * limit / size, ay * limit / size
            body.vx += ax * STEP_S
            body.vy += ay * STEP_S
            speed: float = body.speed
            if speed > body.vmax:
                body.vx, body.vy = body.vx * body.vmax / speed, body.vy * body.vmax / speed
            body.x = clamp(body.x + body.vx * STEP_S, -HALF_LENGTH - 1.0, HALF_LENGTH + 1.0)
            body.y = clamp(body.y + body.vy * STEP_S, -HALF_WIDTH - 1.0, HALF_WIDTH + 1.0)
            cadence: float = 0.0 if speed < 0.2 else 1.15 + 0.11 * speed
            body.gait = (body.gait + 2 * math.pi * cadence * STEP_S) % (2 * math.pi)
            move_angle: float = math.atan2(body.vy, body.vx)
            look: float = math.atan2(body.look_y - body.y, body.look_x - body.x)
            desired: float = look
            if speed > 2.5 and abs(wrap(move_angle - look)) < 1.75:
                desired = move_angle
            elif speed > 4.5:
                desired = move_angle
            turn: float = wrap(desired - body.facing)
            step: float = math.radians(520.0) * STEP_S
            body.facing = wrap(body.facing + clamp(turn, -step, step))
        for i, a in enumerate(self.bodies):
            for b in self.bodies[i + 1 :]:
                dx = b.x - a.x
                dy = b.y - a.y
                gap: float = math.hypot(dx, dy)
                if 1e-6 < gap < SEPARATION_M:
                    push: float = min(0.1, (SEPARATION_M - gap) / 2)
                    a.x -= dx / gap * push
                    a.y -= dy / gap * push
                    b.x += dx / gap * push
                    b.y += dy / gap * push

    def update_camera(self) -> tuple[float, float] | None:
        """Pan the broadcast camera after the ball; `None` while a replay is shown.

        Returns:
            Camera centre x and the far half-width, or `None`.
        """
        bx, _, _ = self.ball_position()
        self.camera_x += (clamp(bx, -36.0, 36.0) - self.camera_x) * min(1.0, STEP_S / CAMERA_LAG_S)
        if self.t < self.camera_off_until:
            return None
        return self.camera_x, CAMERA_FAR_HALF_X

    # ----------------------------------------------------------------- periods

    def kick_off_positions(self, team_first: int) -> None:
        """Place both teams in their halves for the opening kick-off.

        Args:
            team_first: the side that kicks off.
        """
        for body in self.bodies:
            s: int = self.sign(body.team)
            dx, dy = self.p.anchors["out_of_possession"][body.role.position]
            ax: float = min(-1.5, -14.0 + dx * 0.9) if body.role.position != "Goalkeeper" else -49.0
            ay: float = dy * 1.1 if body.role.position != "Goalkeeper" else 0.0
            body.x, body.y, body.vx, body.vy = s * ax, s * ay, 0.0, 0.0
            body.goal_x, body.goal_y = body.x, body.y
            body.facing = 0.0 if s > 0 else math.pi
        kicker: Body = self.role(team_first, "Center Forward")
        kicker.x, kicker.y = -self.sign(team_first) * 0.4, 0.0
        partner: Body = self.role(team_first, "Attacking Midfield")
        partner.x, partner.y = -self.sign(team_first) * 1.5, 3.0
        for body in (kicker, partner):
            body.goal_x, body.goal_y = body.x, body.y

    def record(self, step: int) -> None:
        """Store the state at a step needed by the 10 Hz or 25 Hz outputs.

        Args:
            step: step index within the period.
        """
        camera: tuple[float, float] | None = self.update_camera()
        if step % TRACK_EVERY and step % POSE_EVERY:
            return
        players: tuple[tuple[float, float, float, float, float, float], ...] = tuple(
            (b.x, b.y, b.vx, b.vy, b.facing, b.gait) for b in self.bodies
        )
        group: int | None = self.team if self.state != "dead" else None
        carrier: int | None = self.carrier.pid if self.state == "held" and self.carrier is not None else None
        self.snapshots[self.period].append(
            Snapshot(self.period, step, players, self.ball_position(), carrier, group, camera, self.phase_now())
        )

    def run(self) -> None:
        """Simulate both periods."""
        for period in (1, 2):
            self.period = period
            self.reset_period_state()
            self.kick_off_positions(KICK_OFF[period - 1])
            self.camera_x = 0.0
            self.loose_x, self.loose_y = 0.0, 0.0
            self.team = None
            self.restart_kind = "kick_off"
            self.restart_time = 0.0
            kicker: Body = self.role(KICK_OFF[period - 1], "Center Forward")
            steps: int = round(PERIOD_SECONDS[period - 1] / STEP_S)
            for step in range(steps + 1):
                self.t = step * STEP_S
                if step == 0:
                    self.open_possession(kicker, restart=True)
                else:
                    self.direct()
                    self.formation_targets()
                    self.special_targets()
                    self.physics()
                self.record(step)
            self.finish_period()

    def finish_period(self) -> None:
        """Close every event still open at the end of a period."""
        if self.possession is not None:
            self.close_possession("unknown")
        for run in self.runs:
            run.event.end = min(run.event.end, self.t)
        self.runs = []
        for event in self.events:
            if event.period == self.period and event.end < event.start:
                event.end = event.start


# --------------------------------------------------------------------------- pose


@dataclass
class Figure:
    """Individual segment lengths of one player."""

    thigh: float
    shin: float
    upper_arm: float
    forearm: float
    foot: float
    shoulder: float
    hip: float
    trunk: float
    head: float
    ears: float


def figures(params: Params, rng: random.Random, bodies: Sequence[Body]) -> dict[int, Figure]:
    """Draw calibrated segment lengths per player (one body size level for all segments).

    Args:
        params: calibrated parameters.
        rng: the seeded generator.
        bodies: the roster.

    Returns:
        The figure of every player.
    """
    result: dict[int, Figure] = {}
    for body in bodies:
        level: float = rng.uniform(0.15, 0.85)
        jitter: float = 0.05

        def length(name: str) -> float:
            """Segment length at the player's size level with a small per-segment jitter."""
            return params.segment[name].at(clamp(level + rng.uniform(-jitter, jitter), 0.02, 0.98))

        result[body.pid] = Figure(
            thigh=length("thigh_m"),
            shin=length("shin_m"),
            upper_arm=length("upper_arm_m"),
            forearm=length("forearm_m"),
            foot=length("foot_m"),
            shoulder=length("shoulder_width_m"),
            hip=length("hip_width_m"),
            trunk=length("trunk_m"),
            head=length("head_m"),
            ears=length("ear_width_m"),
        )
    return result


def skeleton(
    figure: Figure,
    state: tuple[float, float, float, float, float, float],
    accel: tuple[float, float],
    look: float,
    params: Params,
) -> dict[str, tuple[float, float, float]]:
    """Joint positions of one player from movement, facing, gait phase and calibrated posture.

    Args:
        figure: segment lengths.
        state: `(x, y, vx, vy, facing, gait)` at this moment.
        accel: acceleration `(ax, ay)` in m/s².
        look: head direction in radians.
        params: calibrated parameters (trunk lean and knee flexion against speed).

    Returns:
        Joint name to `(x, y, z)` in metres, z above the ground.
    """
    x, y, vx, vy, facing, gait = state
    speed: float = math.hypot(vx, vy)
    move: float = math.atan2(vy, vx) if speed > 0.3 else facing
    fx, fy = math.cos(facing), math.sin(facing)
    lx, ly = -fy, fx
    mx, my = math.cos(move), math.sin(move)
    along: float = accel[0] * mx + accel[1] * my
    lean_deg: float = interpolate(params.lean_by_speed, speed) - 1.6 * min(0.0, along)
    lean_deg -= 2.2 * max(0.0, -along) if speed > 2.0 else 0.0
    lean: float = math.radians(clamp(lean_deg, -8.0, 28.0))
    lean_dir_x, lean_dir_y = (mx, my) if speed > 1.5 else (fx, fy)
    if along < -2.0 and speed > 2.0:
        lean = -math.radians(min(18.0, 2.5 * -along))
    base_knee: float = math.radians(interpolate(params.knee_by_speed, speed) * 0.7)
    amplitude: float = 0.12 + 0.5 * min(1.0, speed / 7.0)
    joints: dict[str, tuple[float, float, float]] = {}
    legs: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}
    drops: list[float] = []
    for side, sign in (("l", 1.0), ("r", -1.0)):
        swing: float = sign * amplitude * math.sin(gait)
        flex: float = base_knee + math.radians(70.0) * max(0.0, sign * math.cos(gait)) * min(1.0, speed / 5.0)
        knee_f: float = figure.thigh * math.sin(swing)
        knee_z: float = -figure.thigh * math.cos(swing)
        shin_angle: float = swing - flex
        ankle_f: float = knee_f + figure.shin * math.sin(shin_angle)
        ankle_z: float = knee_z - figure.shin * math.cos(shin_angle)
        legs[side] = ((knee_f, sign * figure.hip / 2, knee_z), (ankle_f, sign * (figure.hip / 2 + 0.03), ankle_z))
        drops.append(-ankle_z)
    hip_z: float = 0.085 + max(drops)
    joints["midHip"] = (x, y, hip_z)
    for side, ((kf, ks, kz), (af, as_, az)) in legs.items():
        sign = 1.0 if side == "l" else -1.0
        hip_x: float = x + sign * figure.hip / 2 * lx
        hip_y: float = y + sign * figure.hip / 2 * ly
        joints[side + "Hip"] = (hip_x, hip_y, hip_z)
        joints[side + "Knee"] = (x + kf * mx + ks * lx, y + kf * my + ks * ly, hip_z + kz)
        ankle: tuple[float, float, float] = (x + af * mx + as_ * lx, y + af * my + as_ * ly, max(0.07, hip_z + az))
        joints[side + "Ankle"] = ankle
        joints[side + "Heel"] = (
            ankle[0] - 0.25 * figure.foot * mx,
            ankle[1] - 0.25 * figure.foot * my,
            max(0.03, ankle[2] - 0.04),
        )
        joints[side + "BigToe"] = (
            ankle[0] + 0.75 * figure.foot * mx,
            ankle[1] + 0.75 * figure.foot * my,
            max(0.025, ankle[2] - 0.05),
        )
    neck: tuple[float, float, float] = (
        x + figure.trunk * math.sin(lean) * lean_dir_x,
        y + figure.trunk * math.sin(lean) * lean_dir_y,
        hip_z + figure.trunk * math.cos(lean),
    )
    joints["neck"] = neck
    hx, hy = math.cos(look), math.sin(look)
    hlx, hly = -hy, hx
    joints["nose"] = (neck[0] + 0.17 * hx, neck[1] + 0.17 * hy, neck[2] + 0.12)
    for side, sign in (("l", 1.0), ("r", -1.0)):
        joints[side + "Ear"] = (
            neck[0] - 0.02 * hx + sign * figure.ears / 2 * hlx,
            neck[1] - 0.02 * hy + sign * figure.ears / 2 * hly,
            neck[2] + 0.19,
        )
        shoulder: tuple[float, float, float] = (
            neck[0] + sign * figure.shoulder / 2 * lx,
            neck[1] + sign * figure.shoulder / 2 * ly,
            neck[2] - 0.05,
        )
        joints[side + "Shoulder"] = shoulder
        arm: float = -sign * (0.15 + 0.6 * min(1.0, speed / 7.0)) * math.sin(gait)
        elbow: tuple[float, float, float] = (
            shoulder[0] + figure.upper_arm * math.sin(arm) * fx + sign * 0.05 * lx,
            shoulder[1] + figure.upper_arm * math.sin(arm) * fy + sign * 0.05 * ly,
            shoulder[2] - figure.upper_arm * math.cos(arm),
        )
        joints[side + "Elbow"] = elbow
        bend: float = arm + math.radians(25.0 + 60.0 * min(1.0, speed / 5.0))
        joints[side + "Wrist"] = (
            elbow[0] + figure.forearm * math.sin(bend) * fx + sign * 0.02 * lx,
            elbow[1] + figure.forearm * math.sin(bend) * fy + sign * 0.02 * ly,
            elbow[2] - figure.forearm * math.cos(bend),
        )
    return joints


# --------------------------------------------------------------------------- simulation and writers


def in_camera(camera: tuple[float, float] | None, x: float, y: float) -> bool:
    """Whether a point lies inside the broadcast footprint.

    Args:
        camera: camera centre x and far half-width, or `None` during a replay.
        x: point x.
        y: point y.

    Returns:
        True when the point is visible.
    """
    if camera is None or y < CAMERA_NEAR_Y or y > CAMERA_FAR_Y:
        return False
    half: float = CAMERA_NEAR_HALF_X + (y - CAMERA_NEAR_Y) / (CAMERA_FAR_Y - CAMERA_NEAR_Y) * (
        camera[1] - CAMERA_NEAR_HALF_X
    )
    return abs(x - camera[0]) <= half


def corners(camera: tuple[float, float] | None) -> dict[str, float | None]:
    """SkillCorner `image_corners_projection` of the footprint.

    Args:
        camera: camera centre x and far half-width, or `None` during a replay.

    Returns:
        The eight corner coordinates (null during a replay).
    """
    keys: tuple[str, ...] = (
        "x_top_left",
        "y_top_left",
        "x_bottom_left",
        "y_bottom_left",
        "x_bottom_right",
        "y_bottom_right",
        "x_top_right",
        "y_top_right",
    )
    if camera is None:
        return dict.fromkeys(keys)
    cx, half = camera
    values: tuple[float, ...] = (
        cx - half,
        CAMERA_FAR_Y,
        cx - CAMERA_NEAR_HALF_X,
        CAMERA_NEAR_Y,
        cx + CAMERA_NEAR_HALF_X,
        CAMERA_NEAR_Y,
        cx + half,
        CAMERA_FAR_Y,
    )
    return {key: round(value, 2) for key, value in zip(keys, values, strict=True)}


def pose_visibility(
    match: Match, snapshots: Sequence[Snapshot], rng: random.Random
) -> dict[tuple[int, int, int], bool]:
    """Decide, per period, pose step and player, whether a skeleton is observed.

    Visible means detected by the camera and within `POSE_RADIUS_M` of the ball, or one of the two
    players of an engagement in its pose window. Short dropouts remove otherwise visible poses
    (value False: listed in the pose frame without joints).

    Args:
        match: the simulated match (roster and events).
        snapshots: recorded steps of every period.
        rng: the seeded generator.

    Returns:
        `(period, step, player)` to True (pose) or False (listed, no pose); absent means not listed.
    """
    windows: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for event in match.events:
        if event.kind == "on_ball_engagement" and event.carrier is not None:
            span: tuple[float, float] = (event.start - ENGAGEMENT_POSE_S[0], event.end + ENGAGEMENT_POSE_S[1])
            windows.setdefault((event.period, event.pid), []).append(span)
            windows.setdefault((event.period, event.carrier), []).append(span)
    flags: dict[tuple[int, int, int], bool] = {}
    dropout: dict[int, int] = {b.pid: 0 for b in match.bodies}
    for snap in snapshots:
        if snap.step % POSE_EVERY:
            continue
        t: float = snap.step * STEP_S
        bx, by, _ = snap.ball
        for body, state in zip(match.bodies, snap.players, strict=True):
            x, y = state[0], state[1]
            if not in_camera(snap.camera, x, y):
                continue
            forced: bool = any(a <= t <= b for a, b in windows.get((snap.period, body.pid), []))
            near: bool = math.hypot(x - bx, y - by) <= POSE_RADIUS_M
            if not (near or forced):
                continue
            if dropout[body.pid] > 0:
                dropout[body.pid] -= 1
                flags[(snap.period, snap.step, body.pid)] = False
                continue
            if not forced and rng.random() < DROPOUT_START:
                dropout[body.pid] = rng.randint(4, 20)
                flags[(snap.period, snap.step, body.pid)] = False
                continue
            flags[(snap.period, snap.step, body.pid)] = True
    return flags


def segment_phases(match: Match, first_frame: dict[int, int]) -> list[dict[str, JsonValue]]:
    """Cut the per-frame possession phases into Phases of Play rows.

    Args:
        match: the simulated match.
        first_frame: first tracking frame of each period.

    Returns:
        Phase rows in SkillCorner's column names.
    """
    rows: list[dict[str, JsonValue]] = []
    for period in (1, 2):
        frames: list[Snapshot] = [s for s in match.snapshots[period] if s.step % TRACK_EVERY == 0]
        segments: list[list[int | str | None]] = []
        for snap in frames:
            frame: int = first_frame[period] + snap.step // TRACK_EVERY
            key: tuple[int, str] | None = snap.phase
            team: int | None = key[0] if key else None
            kind: str | None = key[1] if key else None
            if segments and segments[-1][0] == team and segments[-1][1] == kind and segments[-1][3] == frame - 1:
                segments[-1][3] = frame
            else:
                segments.append([team, kind, frame, frame])
        merged: list[list[int | str | None]] = []
        for segment in segments:
            if segment[0] is None:
                merged.append(segment)
                continue
            start, end = segment[2], segment[3]
            short: bool = isinstance(start, int) and isinstance(end, int) and (end - start) / 10 < MIN_PHASE_S
            if (
                merged
                and merged[-1][0] == segment[0]
                and merged[-1][3] == (start - 1 if isinstance(start, int) else None)
                and (short or merged[-1][1] == segment[1])
            ):
                merged[-1][3] = end
            else:
                merged.append(segment)
        for segment in merged:
            team_value, kind_value, start_value, end_value = segment
            if not isinstance(team_value, int) or not isinstance(kind_value, str):
                continue
            if not isinstance(start_value, int) or not isinstance(end_value, int) or end_value - start_value < 10:
                continue
            sign: int = attack_sign(team_value, period)
            start_ms: int = PERIOD_CLOCK_MS[period - 1] + (start_value - first_frame[period]) * 100
            end_ms: int = PERIOD_CLOCK_MS[period - 1] + (end_value - first_frame[period]) * 100
            rows.append(
                {
                    "index": len(rows) + 1,
                    "match_id": MATCH_ID,
                    "frame_start": start_value,
                    "frame_end": end_value,
                    "time_start": minute_clock(start_ms),
                    "time_end": minute_clock(end_ms),
                    "minute_start": start_ms // 60000,
                    "second_start": start_ms // 1000 % 60,
                    "duration": round((end_ms - start_ms) / 1000, 1),
                    "period": period,
                    "attacking_side": side_label(sign),
                    "team_in_possession_id": team_value,
                    "team_in_possession_shortname": ROSTERS[team_value][0],
                    "team_in_possession_phase_type": kind_value,
                    "team_out_of_possession_phase_type": match.p.phase_pairs.get(kind_value, kind_value),
                }
            )
    return rows


def minute_clock(ms: int) -> str:
    """SkillCorner Dynamic Events clock string `MM:SS.d`.

    Args:
        ms: match clock in milliseconds.

    Returns:
        The clock text.
    """
    return f"{ms // 60000:02d}:{ms % 60000 / 1000:04.1f}"


def stamp(ms: int) -> str:
    """Tracking time stamp `HH:MM:SS.ff` of a match clock.

    Args:
        ms: match clock in milliseconds.

    Returns:
        The time stamp text.
    """
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms % 60000 / 1000:05.2f}"


@functools.lru_cache(maxsize=1)
def simulate() -> Simulation:
    """Run the deterministic simulation once per process.

    Returns:
        The simulated match.
    """
    params: Params = Params.from_calibration(load_calibration())
    match: Match = Match(params)
    match.run()
    first_frame: dict[int, int] = {1: FIRST_FRAME}
    steps: dict[int, int] = {period: round(PERIOD_SECONDS[period - 1] / STEP_S) for period in (1, 2)}
    first_frame[2] = FIRST_FRAME + steps[1] // TRACK_EVERY + PERIOD_GAP_FRAMES
    rng: random.Random = random.Random(SEED + 1)
    flags: dict[tuple[int, int, int], bool] = pose_visibility(match, match.snapshots[1] + match.snapshots[2], rng)
    quality: dict[int, float] = {b.pid: rng.uniform(0.05, 0.6) for b in match.bodies}
    for event in match.events:
        if event.kind == "on_ball_engagement":
            quality[event.pid] = min(quality[event.pid], rng.uniform(0.05, 0.3))
    finalise_events(match)
    return Simulation(
        bodies=match.bodies,
        snapshots=match.snapshots,
        events=match.events,
        phases=segment_phases(match, first_frame),
        score=dict(match.score),
        steps=steps,
        first_frame=first_frame,
        pose_flags=flags,
        quality=quality,
    )


def finalise_events(match: Match) -> None:
    """Fill the columns that are only known after the match: shots of the chain and run speeds.

    Args:
        match: the simulated match.
    """
    for event in match.events:
        shot: bool = event.chain in match.shot_chains
        goal: bool = match.shot_chains.get(event.chain, False)
        if event.kind in ("player_possession", "on_ball_engagement"):
            event.fields.setdefault("lead_to_shot", shot)
            event.fields.setdefault("lead_to_goal", goal)
        if event.kind == "on_ball_engagement":
            event.fields.setdefault("end_type", "")


def metadata() -> dict[str, JsonValue]:
    """SkillCorner match JSON of the simulation (invented clubs, players and venue).

    Returns:
        The match document.
    """
    sim: Simulation = simulate()
    periods: list[JsonValue] = []
    for period in (1, 2):
        start: int = sim.first_frame[period]
        end: int = start + sim.steps[period] // TRACK_EVERY
        periods.append(
            {
                "period": period,
                "name": f"period_{period}",
                "start_frame": start,
                "end_frame": end,
                "duration_frames": end - start,
                "duration_minutes": round((end - start) / 600, 2),
            }
        )
    players: list[JsonValue] = []
    result: dict[str, JsonValue] = {
        "id": MATCH_ID,
        "date_time": "2026-12-18T15:00:00Z",
        "pitch_length": HALF_LENGTH * 2,
        "pitch_width": HALF_WIDTH * 2,
        "stadium": {"name": "Training ground"},
        "home_team_side": list(HOME_TEAM_SIDE),
        "home_team_score": sim.score[HOME],
        "away_team_score": sim.score[AWAY],
        "match_periods": periods,
        "status": "closed",
    }
    for side, team in (("home", HOME), ("away", AWAY)):
        name, code, colour, names = ROSTERS[team]
        result[side + "_team"] = {"id": team, "name": name, "short_name": name, "acronym": code}
        result[side + "_team_kit"] = {"jersey_color": colour, "number_color": NUMBER_COLOURS[team]}
        for number, alias in enumerate(names.split(), 1):
            pid: int = player(team, number)
            role: Role = ROLES[number - 1]
            players.append(
                {
                    "id": pid,
                    "team_id": team,
                    "number": number,
                    "first_name": "",
                    "last_name": alias,
                    "short_name": alias,
                    "trackable_object": pid,
                    "start_time": "00:00:00",
                    "player_role": {
                        "name": role.position,
                        "position_group": role.position_group,
                        "acronym": role.acronym,
                    },
                }
            )
    result["players"] = players
    return result


def frame_of(sim: Simulation, period: int, seconds: float) -> int:
    """Tracking frame of a time in a period.

    Args:
        sim: the simulation.
        period: 1 or 2.
        seconds: seconds since the period started.

    Returns:
        The frame number, limited to the period.
    """
    offset: int = min(sim.steps[period] // TRACK_EVERY, max(0, round(seconds * 10)))
    return sim.first_frame[period] + offset


def tracking_rows(sim: Simulation) -> Iterator[dict[str, JsonValue]]:
    """Yield the 10 Hz tracking frames in SkillCorner's JSONL layout.

    Args:
        sim: the simulation.

    Yields:
        One frame per 100 ms of each period.
    """
    for period in (1, 2):
        for snap in sim.snapshots[period]:
            if snap.step % TRACK_EVERY:
                continue
            ms: int = PERIOD_CLOCK_MS[period - 1] + snap.step * 20
            players: list[JsonValue] = [
                {
                    "player_id": body.pid,
                    "x": round(state[0], 2),
                    "y": round(state[1], 2),
                    "is_detected": in_camera(snap.camera, state[0], state[1]),
                }
                for body, state in zip(sim.bodies, snap.players, strict=True)
            ]
            bx, by, bz = snap.ball
            group: str | None = None if snap.group is None else ("home team" if snap.group == HOME else "away team")
            yield {
                "frame": sim.first_frame[period] + snap.step // TRACK_EVERY,
                "timestamp": stamp(ms),
                "period": period,
                "ball_data": {
                    "x": round(bx, 2),
                    "y": round(by, 2),
                    "z": round(bz, 2),
                    "is_detected": in_camera(snap.camera, bx, by),
                },
                "possession": {"player_id": snap.carrier, "group": group},
                "image_corners_projection": corners(snap.camera),
                "player_data": players,
            }


def pose_rows(sim: Simulation, params: Params) -> Iterator[dict[str, JsonValue]]:
    """Yield the 25 Hz pose frames with calibrated joint uncertainty and correlated measurement noise.

    Args:
        sim: the simulation.
        params: calibrated parameters.

    Yields:
        One frame per 40 ms of each period.
    """
    rng: random.Random = random.Random(SEED + 2)
    shapes: dict[int, Figure] = figures(params, rng, sim.bodies)
    noise: dict[tuple[int, str], tuple[float, float, float]] = {}
    level: dict[int, float] = dict(sim.quality)
    previous: dict[int, tuple[float, float]] = {}
    for period in (1, 2):
        poses: list[Snapshot] = [s for s in sim.snapshots[period] if s.step % POSE_EVERY == 0]
        for snap in poses:
            ms: int = PERIOD_CLOCK_MS[period - 1] + snap.step * 20
            bx, by, _ = snap.ball
            entries: list[JsonValue] = []
            for body, state in zip(sim.bodies, snap.players, strict=True):
                flag: bool | None = sim.pose_flags.get((period, snap.step, body.pid))
                velocity: tuple[float, float] = (state[2], state[3])
                before: tuple[float, float] = previous.get(body.pid, velocity)
                previous[body.pid] = velocity
                if flag is None:
                    continue
                entry: dict[str, JsonValue] = {
                    "player_id": body.pid,
                    "x": round(state[0], 3),
                    "y": round(state[1], 3),
                    "is_detected": flag,
                }
                if not flag:
                    entry["joints"] = None
                    entries.append(entry)
                    continue
                accel: tuple[float, float] = ((velocity[0] - before[0]) / 0.04, (velocity[1] - before[1]) / 0.04)
                look: float = math.atan2(by - state[1], bx - state[0])
                turn: float = clamp(wrap(look - state[4]), -1.0, 1.0)
                joints: dict[str, tuple[float, float, float]] = skeleton(
                    shapes[body.pid], state, accel, state[4] + turn, params
                )
                base: float = level[body.pid]
                level[body.pid] = clamp(base + rng.gauss(0.0, 0.01) + 0.01 * (sim.quality[body.pid] - base), 0.02, 0.9)
                payload: dict[str, JsonValue] = {}
                for name in JOINT_NAMES:
                    u: float = clamp(base + rng.gauss(0.0, 0.05), 0.0, 0.97)
                    spike: bool = name in EXTREMITIES and rng.random() < 0.02
                    if spike:
                        u = rng.uniform(0.95, 1.0)
                    error_cm: float = params.joint_error[name].at(u)
                    sd: float = error_cm / 100 / 4.0
                    nx, ny, nz = noise.get((body.pid, name), (0.0, 0.0, 0.0))
                    nx = 0.8 * nx + 0.6 * rng.gauss(0.0, sd)
                    ny = 0.8 * ny + 0.6 * rng.gauss(0.0, sd)
                    nz = 0.8 * nz + 0.6 * rng.gauss(0.0, sd * 0.6)
                    noise[(body.pid, name)] = (nx, ny, nz)
                    jx, jy, jz = joints[name]
                    if spike:
                        nx, ny = nx * 2.5, ny * 2.5
                    payload[name] = {
                        "xyz": [round(jx + nx, 2), round(jy + ny, 2), round(max(0.0, jz + nz), 2)],
                        "p90_mae_cm": round(error_cm, 2),
                    }
                entry["joints"] = payload
                entries.append(entry)
            yield {
                "frame": sim.first_frame[period] * 5 // 2 + snap.step // POSE_EVERY,
                "timestamp": stamp(ms),
                "period": period,
                "player_data": entries,
            }


def position_at(sim: Simulation, period: int, seconds: float, pid: int) -> tuple[float, float]:
    """Tracking position of a player at a time.

    Args:
        sim: the simulation.
        period: 1 or 2.
        seconds: seconds since the period started.
        pid: the player.

    Returns:
        `(x, y)` in tracking coordinates.
    """
    frames: list[Snapshot] = sim.snapshots[period]
    step: int = min(sim.steps[period], max(0, round(seconds * 10)) * TRACK_EVERY)
    index: int = 0
    low: int = 0
    high: int = len(frames) - 1
    while low <= high:
        middle: int = (low + high) // 2
        if frames[middle].step < step:
            low = middle + 1
        else:
            index = middle
            high = middle - 1
    order: int = next(i for i, b in enumerate(sim.bodies) if b.pid == pid)
    state: tuple[float, float, float, float, float, float] = frames[index].players[order]
    return state[0], state[1]


def event_rows(sim: Simulation) -> list[dict[str, JsonValue]]:
    """Dynamic Events rows in SkillCorner's column names, coordinates attack-normalised per row.

    Args:
        sim: the simulation.

    Returns:
        The rows in time order.
    """
    names: dict[int, str] = {}
    positions: dict[int, str] = {}
    for team in (HOME, AWAY):
        for number, alias in enumerate(ROSTERS[team][3].split(), 1):
            names[player(team, number)] = alias
            positions[player(team, number)] = ROLES[number - 1].acronym
    codes: dict[str, int] = {"player_possession": 8, "passing_option": 7, "on_ball_engagement": 6, "off_ball_run": 1}
    ordered: list[Event] = sorted(sim.events, key=lambda e: (e.period, round(e.start, 2), codes[e.kind]))
    possession_ids: dict[tuple[int, int], str] = {}
    rows: list[dict[str, JsonValue]] = []
    score: dict[int, int] = {HOME: 0, AWAY: 0}
    for index, event in enumerate(ordered):
        sign: int = attack_sign(event.team, event.period)
        start_frame: int = frame_of(sim, event.period, event.start)
        end_frame: int = max(start_frame, frame_of(sim, event.period, event.end))
        start_ms: int = PERIOD_CLOCK_MS[event.period - 1] + (start_frame - sim.first_frame[event.period]) * 100
        end_ms: int = PERIOD_CLOCK_MS[event.period - 1] + (end_frame - sim.first_frame[event.period]) * 100
        x0, y0 = position_at(sim, event.period, event.start, event.pid)
        x1, y1 = position_at(sim, event.period, event.end, event.pid)
        event_id: str = f"{codes[event.kind]}_{index}"
        phase: dict[str, JsonValue] | None = next(
            (
                p
                for p in sim.phases
                if p["period"] == event.period
                and isinstance(p["frame_start"], int)
                and isinstance(p["frame_end"], int)
                and p["frame_start"] <= start_frame <= p["frame_end"]
            ),
            None,
        )
        opponent: int = AWAY if event.team == HOME else HOME
        row: dict[str, JsonValue] = {
            "event_id": event_id,
            "index": index,
            "match_id": MATCH_ID,
            "frame_start": start_frame,
            "frame_end": end_frame,
            "time_start": minute_clock(start_ms),
            "time_end": minute_clock(end_ms),
            "minute_start": start_ms // 60000,
            "second_start": start_ms // 1000 % 60,
            "duration": round((end_frame - start_frame) / 10, 1),
            "period": event.period,
            "attacking_side": side_label(sign),
            "event_type": event.kind,
            "event_subtype": event.subtype or "",
            "player_id": event.pid,
            "player_name": names[event.pid],
            "player_position": positions[event.pid],
            "team_id": event.team,
            "team_shortname": ROSTERS[event.team][0],
            "x_start": round(sign * x0, 2),
            "y_start": round(sign * y0, 2),
            "x_end": round(sign * x1, 2),
            "y_end": round(sign * y1, 2),
            "team_score": score[event.team],
            "opponent_team_score": score[opponent],
            "game_state": "drawing"
            if score[event.team] == score[opponent]
            else ("winning" if score[event.team] > score[opponent] else "losing"),
        }
        if phase is not None:
            row["phase_index"] = phase["index"]
            in_phase: JsonValue = phase["team_in_possession_phase_type"]
            out_phase: JsonValue = phase["team_out_of_possession_phase_type"]
            row["team_in_possession_phase_type"] = in_phase
            row["team_out_of_possession_phase_type"] = out_phase
        if event.carrier is not None and event.kind != "player_possession":
            row["player_in_possession_id"] = event.carrier
            row["player_in_possession_name"] = names[event.carrier]
            row["player_in_possession_position"] = positions[event.carrier]
            key: tuple[int, int] = (event.period, event.carrier)
            if key in possession_ids:
                row["associated_player_possession_event_id"] = possession_ids[key]
        fields: dict[str, JsonValue] = dict(event.fields)
        if event.kind == "player_possession":
            possession_ids[(event.period, event.pid)] = event_id
            row["end_type"] = fields.get("end_type") or "unknown"
            row["carry"] = bool(fields.get("carry"))
            row["one_touch"] = end_frame - start_frame <= 2
            row["lead_to_shot"] = bool(fields.get("lead_to_shot"))
            row["lead_to_goal"] = bool(fields.get("lead_to_goal"))
            row["n_passing_options"] = fields.get("n_passing_options", 0)
            if row["end_type"] == "shot" and fields.get("lead_to_goal") is True:
                score[event.team] += 1
            if row["end_type"] == "pass":
                target: JsonValue = fields.get("player_targeted_id")
                row["pass_outcome"] = fields.get("pass_outcome")
                row["pass_distance"] = fields.get("pass_distance")
                if isinstance(target, int):
                    row["player_targeted_id"] = target
                    row["player_targeted_name"] = names[target]
                    row["player_targeted_position"] = positions[target]
                for source, column in (
                    ("target_x_pass", "player_targeted_x_pass"),
                    ("target_y_pass", "player_targeted_y_pass"),
                    ("target_x_reception", "player_targeted_x_reception"),
                    ("target_y_reception", "player_targeted_y_reception"),
                ):
                    value: JsonValue = fields.get(source)
                    row[column] = round(sign * value, 2) if isinstance(value, (int, float)) else ""
                threat: JsonValue = fields.get("player_targeted_xthreat")
                row["player_targeted_xthreat"] = threat if isinstance(threat, (int, float)) else ""
        elif event.kind == "passing_option":
            for column in ("xthreat", "xpass_completion", "targeted", "received", "dangerous"):
                row[column] = fields.get(column)
            row["peak_passing_option_frame"] = end_frame
        elif event.kind == "on_ball_engagement":
            row["end_type"] = fields.get("end_type") or ""
            row["lead_to_shot"] = bool(fields.get("lead_to_shot"))
            row["lead_to_goal"] = bool(fields.get("lead_to_goal"))
            row["pressing_chain"] = bool(fields.get("pressing_chain"))
            row["interplayer_distance_start"] = fields.get("interplayer_distance_start")
        elif event.kind == "off_ball_run":
            distance: float = math.hypot(x1 - x0, y1 - y0)
            seconds: float = max(0.1, (end_frame - start_frame) / 10)
            row["distance_covered"] = round(distance, 2)
            row["speed_avg"] = round(distance / seconds * 3.6, 1)
            row["targeted"] = bool(fields.get("targeted"))
            row["received"] = bool(fields.get("received"))
        rows.append(row)
    for row in rows:
        for key, value in list(row.items()):
            if isinstance(value, bool):
                row[key] = "True" if value else "False"
            elif value is None:
                row[key] = ""
    return rows


def write_csv(path: Path, rows: Sequence[Mapping[str, JsonValue]]) -> None:
    """Write rows with the union of their columns, in first-seen order.

    Args:
        path: output file.
        rows: the rows.
    """
    columns: dict[str, None] = {}
    for row in rows:
        for key in row:
            columns.setdefault(key, None)
    with path.open("w", encoding="utf-8", newline="") as out:
        writer: csv.DictWriter[str] = csv.DictWriter(out, fieldnames=list(columns), restval="")
        writer.writeheader()
        writer.writerows(rows)


def write(folder: Path) -> None:
    """Create the isolated raw input tree of the simulation (never the configured store).

    Args:
        folder: an empty working folder.
    """
    sim: Simulation = simulate()
    params: Params = Params.from_calibration(load_calibration())
    raw: Path = folder / "data" / "raw" / str(MATCH_ID)
    poses: Path = raw.parent / "bodypose_sample"
    raw.mkdir(parents=True)
    poses.mkdir()
    (raw / f"{MATCH_ID}_match.json").write_text(json.dumps(metadata()), encoding="utf-8")
    with (raw / f"{MATCH_ID}_tracking_extrapolated.jsonl").open("w", encoding="utf-8", newline="\n") as tracking:
        for row in tracking_rows(sim):
            tracking.write(json.dumps(row, separators=(",", ":")) + "\n")
    with gzip.open(poses / f"sample_{MATCH_ID}_simulation.jsonl.gz", "wt", encoding="utf-8", newline="\n") as pose:
        for row in pose_rows(sim, params):
            pose.write(json.dumps(row, separators=(",", ":")) + "\n")
    write_csv(raw / f"{MATCH_ID}_dynamic_events.csv", event_rows(sim))
    write_csv(raw / f"{MATCH_ID}_phases_of_play.csv", sim.phases)


def summary() -> dict[str, float]:
    """Realised aggregates of the simulation, for comparison with the calibration.

    Returns:
        Counts, rates, shares and speed quantiles of the simulated match.
    """
    sim: Simulation = simulate()
    minutes: float = sum(PERIOD_SECONDS) / 60
    result: dict[str, float] = {
        "minutes": round(minutes, 2),
        "goals_home": sim.score[HOME],
        "goals_away": sim.score[AWAY],
    }
    kinds: dict[str, int] = {}
    for event in sim.events:
        label: str = event.kind if event.kind != "player_possession" else str(event.fields.get("end_type"))
        kinds[label] = kinds.get(label, 0) + 1
    for label, count in sorted(kinds.items()):
        result[f"n_{label}"] = count
    passes: list[Event] = [e for e in sim.events if e.fields.get("end_type") == "pass"]
    completed: int = sum(1 for e in passes if e.fields.get("pass_outcome") == "successful")
    result["pass_completion"] = round(completed / len(passes), 3) if passes else 0.0
    result["n_phases"] = len(sim.phases)
    speeds: list[float] = []
    detected: int = 0
    total: int = 0
    for period in (1, 2):
        for snap in sim.snapshots[period]:
            if snap.step % TRACK_EVERY:
                continue
            for body, state in zip(sim.bodies, snap.players, strict=True):
                total += 1
                detected += in_camera(snap.camera, state[0], state[1])
                if body.role.movement != "goalkeeper":
                    speeds.append(math.hypot(state[2], state[3]))
    changes: list[float] = []
    for period in (1, 2):
        track: list[Snapshot] = [snap for snap in sim.snapshots[period] if snap.step % TRACK_EVERY == 0]
        for later, earlier in zip(track[4:], track):
            for body, now, then in zip(sim.bodies, later.players, earlier.players, strict=True):
                if body.role.movement != "goalkeeper":
                    changes.append((math.hypot(now[2], now[3]) - math.hypot(then[2], then[3])) / 0.4)
    accelerations: list[float] = sorted(c for c in changes if c > 0)
    decelerations: list[float] = sorted(-c for c in changes if c < 0)
    for level in (0.9, 0.99):
        result[f"outfield_accel_p{round(level * 100)}"] = round(accelerations[int(level * (len(accelerations) - 1))], 2)
        result[f"outfield_decel_p{round(level * 100)}"] = round(decelerations[int(level * (len(decelerations) - 1))], 2)
    speeds.sort()
    for level in (0.5, 0.9, 0.99):
        result[f"outfield_speed_p{round(level * 100)}"] = round(speeds[int(level * (len(speeds) - 1))], 2)
    result["tracking_detected_share"] = round(detected / total, 3)
    observed: int = sum(1 for flag in sim.pose_flags.values() if flag)
    result["pose_present_share"] = round(observed / (total * 2.5), 3)
    result["pose_observations"] = observed
    return result
