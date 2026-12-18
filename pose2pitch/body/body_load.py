"""Potential-risk actions seen in movement and body pose (body_load_v1, EXPERIMENTAL).

A flag marks one demanding action and the limb that carries it. It is a rule on measured movement, not
an injury prediction: SkillCorner Open Data holds no injury records, so no rate, probability or
diagnosis can be fitted or claimed. Thresholds are project settings (`BodyLoadPolicy`), not clinical
limits.

* `hard_braking`, `sharp_cut`: change of the causal 10 Hz velocity over 400 ms, split along and across
  the running direction. The loaded leg is the foot planted furthest against the acceleration.
* `sprint`: high running speed. Both thighs are marked, because tracking cannot tell which one works harder.
* `arm_support`: a hand near the ground while the hips are low, such as breaking a fall.

Both velocities come from a regression over the past 400 ms, so an action is dated 400 ms before the
sample that completes it. Extrapolated tracking is excluded. Without reliable foot joints the side stays
unknown and both legs are marked.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from typing import Literal, NamedTuple, Sequence, TypedDict

import duckdb

from pose2pitch.space.kinematics import KINEMATICS_VERSION
from pose2pitch.data.services import period_clocks
from pose2pitch.data.sync import PeriodClock, to_clock

BODY_LOAD_VERSION = "body_load_v1"
VELOCITY_GAP_MS = 400
SAMPLE_MS = 100
POSE_SAMPLE_MS = 40

Kind = Literal["hard_braking", "sharp_cut", "sprint", "arm_support"]
Level = Literal["elevated", "high"]
Vector = tuple[float, float]


@dataclass(frozen=True)
class BodyLoadPolicy:
    """Thresholds of `body_load_v1`. Project settings for sports analytics, not clinical limits."""

    moving_mps: float = 4.0
    braking_mps2: float = 3.0
    hard_braking_mps2: float = 4.5
    cutting_mps2: float = 3.0
    hard_cutting_mps2: float = 4.5
    sprint_mps: float = 7.0
    high_sprint_mps: float = 8.0
    shallow_knee_deg: float = 30.0
    max_speed_mps: float = 11.0
    max_accel_mps2: float = 9.0
    min_action_ms: int = 200
    min_sprint_ms: int = 500
    merge_gap_ms: int = 300
    hand_height_m: float = 0.3
    low_hip_height_m: float = 0.6
    min_support_ms: int = 160
    max_angle_error_cm: float = 15.0
    max_position_error_cm: float = 25.0
    min_foot_separation_m: float = 0.15
    pose_tolerance_ms: int = 60


class Motion(NamedTuple):
    """Causal velocity of one player at one 10 Hz sample of one period."""

    timestamp_ms: int
    vx: float
    vy: float


class Hit(NamedTuple):
    """One sample above a threshold. `value` is an acceleration (m/s²) or a speed (m/s)."""

    timestamp_ms: int
    value: float
    speed_mps: float
    direction: Vector


class Joint(NamedTuple):
    """Measured joint position in metres with SkillCorner's p90 error in centimetres."""

    x: float
    y: float
    z: float
    error_cm: float


class LegLoad(NamedTuple):
    """Leg that carries an action and its knee flexion. Both can be unknown."""

    side: Literal["left", "right"] | None
    knee_flexion_deg: float | None


class Action(TypedDict):
    """One potential-risk action on the match clock of its period."""

    kind: Kind
    level: Level
    start_ms: int
    end_ms: int
    peak_ms: int
    peak_value: float
    unit: Literal["m/s²", "m/s", "m"]
    speed_mps: float | None
    side: Literal["left", "right"] | None
    limbs: list[str]
    knee_flexion_deg: float | None
    shallow_knee: bool


def movement_hits(samples: Sequence[Motion], policy: BodyLoadPolicy) -> dict[Kind, list[Hit]]:
    """Samples of one player and period that cross a braking, cutting or sprinting threshold.

    Args:
        samples: 10 Hz causal velocities ordered by time. Gaps are never bridged.
        policy: thresholds.

    Returns:
        Threshold crossings per action kind, dated at the middle of the velocity change.
    """
    by_time: dict[int, Motion] = {sample.timestamp_ms: sample for sample in samples}
    hits: dict[Kind, list[Hit]] = {"hard_braking": [], "sharp_cut": [], "sprint": []}
    for sample in samples:
        speed: float = math.hypot(sample.vx, sample.vy)
        if speed > policy.max_speed_mps:
            continue
        if speed >= policy.sprint_mps:
            heading: Vector = (sample.vx / speed, sample.vy / speed)
            hits["sprint"].append(
                Hit(timestamp_ms=sample.timestamp_ms, value=speed, speed_mps=speed, direction=heading)
            )
        before: Motion | None = by_time.get(sample.timestamp_ms - VELOCITY_GAP_MS)
        if before is None:
            continue
        entry: float = math.hypot(before.vx, before.vy)
        if not policy.moving_mps <= entry <= policy.max_speed_mps:
            continue
        ax: float = (sample.vx - before.vx) * 1000 / VELOCITY_GAP_MS
        ay: float = (sample.vy - before.vy) * 1000 / VELOCITY_GAP_MS
        size: float = math.hypot(ax, ay)
        if size > policy.max_accel_mps2 or size < min(policy.braking_mps2, policy.cutting_mps2):
            continue
        ux, uy = before.vx / entry, before.vy / entry
        braking: float = -(ax * ux + ay * uy)
        across: float = abs(ax * uy - ay * ux)
        moment: int = sample.timestamp_ms - VELOCITY_GAP_MS
        direction: Vector = (ax / size, ay / size)
        if braking >= policy.braking_mps2 and braking >= across:
            hits["hard_braking"].append(Hit(timestamp_ms=moment, value=braking, speed_mps=entry, direction=direction))
        elif across >= policy.cutting_mps2:
            hits["sharp_cut"].append(Hit(timestamp_ms=moment, value=across, speed_mps=entry, direction=direction))
    return hits


def group_hits(hits: Sequence[Hit], merge_gap_ms: int, min_duration_ms: int, sample_ms: int) -> list[list[Hit]]:
    """Join neighbouring hits into actions and drop those shorter than the minimum duration.

    Args:
        hits: threshold crossings ordered by time.
        merge_gap_ms: largest distance between samples of one action.
        min_duration_ms: shortest action, counting each sample's own duration.
        sample_ms: duration of one sample.

    Returns:
        Non-empty groups in time order.
    """
    groups: list[list[Hit]] = []
    for hit in hits:
        if groups and hit.timestamp_ms - groups[-1][-1].timestamp_ms <= merge_gap_ms:
            groups[-1].append(hit)
        else:
            groups.append([hit])
    return [g for g in groups if g[-1].timestamp_ms - g[0].timestamp_ms + sample_ms >= min_duration_ms]


def parse_joints(text: str | None) -> dict[str, Joint]:
    """Complete joints of one SkillCorner skeleton. Anything malformed stays missing."""
    try:
        parsed: object = json.loads(text) if text else None
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    joints: dict[str, Joint] = {}
    for name, item in parsed.items():
        if not isinstance(item, dict):
            continue
        point: object = item.get("xyz")
        error: object = item.get("p90_mae_cm")
        if not isinstance(point, list) or len(point) < 3 or not isinstance(error, (int, float)):
            continue
        numbers: list[float] = [float(v) for v in point[:3] if isinstance(v, (int, float))]
        if len(numbers) == 3 and all(math.isfinite(v) for v in (*numbers, float(error))):
            joints[str(name)] = Joint(x=numbers[0], y=numbers[1], z=numbers[2], error_cm=float(error))
    return joints


def knee_flexion(joints: dict[str, Joint], prefix: Literal["l", "r"], policy: BodyLoadPolicy) -> float | None:
    """Knee flexion in degrees, 0 for a straight leg, or `None` without reliable hip, knee and ankle joints."""
    hip, knee, ankle = (joints.get(prefix + name) for name in ("Hip", "Knee", "Ankle"))
    if hip is None or knee is None or ankle is None:
        return None
    if max(hip.error_cm, knee.error_cm, ankle.error_cm) > policy.max_angle_error_cm:
        return None
    thigh: tuple[float, float, float] = (hip.x - knee.x, hip.y - knee.y, hip.z - knee.z)
    shank: tuple[float, float, float] = (ankle.x - knee.x, ankle.y - knee.y, ankle.z - knee.z)
    lengths: float = math.hypot(*thigh) * math.hypot(*shank)
    if lengths < 1e-6:
        return None
    cosine: float = sum(a * b for a, b in zip(thigh, shank, strict=True)) / lengths
    return 180.0 - math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def loaded_leg(joints: dict[str, Joint], direction: Vector, policy: BodyLoadPolicy) -> LegLoad:
    """Leg planted furthest against the acceleration, if the feet are further apart than their own error.

    Args:
        joints: measured joints at the peak of the action.
        direction: unit acceleration vector on the pitch.
        policy: joint error and foot separation limits.

    Returns:
        The side and its knee flexion, or unknown values.
    """
    left, right = joints.get("lAnkle"), joints.get("rAnkle")
    if left is None or right is None:
        return LegLoad(side=None, knee_flexion_deg=None)
    error_cm: float = max(left.error_cm, right.error_cm)
    if error_cm > policy.max_position_error_cm:
        return LegLoad(side=None, knee_flexion_deg=None)
    # The ground pushes the body along the acceleration, so the supporting foot lies on the opposite side.
    lead: float = (right.x - left.x) * direction[0] + (right.y - left.y) * direction[1]
    if abs(lead) < max(policy.min_foot_separation_m, error_cm / 100):
        return LegLoad(side=None, knee_flexion_deg=None)
    side: Literal["left", "right"] = "left" if lead > 0 else "right"
    return LegLoad(side=side, knee_flexion_deg=knee_flexion(joints, "l" if side == "left" else "r", policy))


def movement_action(kind: Kind, group: Sequence[Hit], leg: LegLoad, policy: BodyLoadPolicy) -> Action:
    """Describe one grouped action with its level and the limb segments to mark.

    Args:
        kind: action kind.
        group: its samples.
        leg: loaded leg at the peak.
        policy: thresholds.

    Returns:
        The action. Braking or cutting over a nearly straight knee counts as `high`.
    """
    peak: Hit = max(group, key=lambda hit: hit.value)
    limit: float = {"hard_braking": policy.hard_braking_mps2, "sharp_cut": policy.hard_cutting_mps2}.get(
        kind, policy.high_sprint_mps
    )
    sprint: bool = kind == "sprint"
    shallow: bool = not sprint and leg.knee_flexion_deg is not None and leg.knee_flexion_deg < policy.shallow_knee_deg
    sides: tuple[str, ...] = ("l", "r") if sprint or leg.side is None else (leg.side[0],)
    segments: tuple[str, ...] = ("Thigh",) if sprint else ("Thigh", "Shank")
    return Action(
        kind=kind,
        level="high" if shallow or peak.value >= limit else "elevated",
        start_ms=group[0].timestamp_ms,
        end_ms=group[-1].timestamp_ms + SAMPLE_MS,
        peak_ms=peak.timestamp_ms,
        peak_value=round(peak.value, 2),
        unit="m/s" if sprint else "m/s²",
        speed_mps=round(peak.speed_mps, 2),
        side=None if sprint else leg.side,
        limbs=[side + segment for side in sides for segment in segments],
        knee_flexion_deg=None if sprint or leg.knee_flexion_deg is None else round(leg.knee_flexion_deg, 1),
        shallow_knee=shallow,
    )


def _peak_joints(
    con: duckdb.DuckDBPyConnection, match_id: int, peaks: Sequence[tuple[int, int, int]], tolerance_ms: int
) -> dict[tuple[int, int, int], dict[str, Joint]]:
    """Nearest measured skeleton of each `(player_id, period, timestamp_ms)` peak within the tolerance."""
    if not peaks:
        return {}
    players, periods, times = (list(column) for column in zip(*peaks, strict=True))
    rows: list[tuple[int, int, int, str]] = con.execute(
        """WITH peaks AS (SELECT unnest(?::BIGINT[]) AS player_id, unnest(?::INTEGER[]) AS period,
                                 unnest(?::BIGINT[]) AS peak)
           SELECT p.player_id, p.period, p.peak, s.joints_json
           FROM peaks p JOIN pose_skeletons s ON s.player_id = p.player_id AND s.period = p.period
             AND s.timestamp_ms BETWEEN p.peak - ? AND p.peak + ?
           WHERE s.match_id = ? AND s.joints_json IS NOT NULL AND s.joints_json <> 'null'
           QUALIFY row_number() OVER (PARTITION BY p.player_id, p.period, p.peak
             ORDER BY abs(s.timestamp_ms - p.peak), s.timestamp_ms, s.source_observation) = 1""",
        [players, periods, times, tolerance_ms, tolerance_ms, match_id],
    ).fetchall()
    return {(player, period, peak): parse_joints(text) for player, period, peak, text in rows}


def _support_actions(
    con: duckdb.DuckDBPyConnection, match_id: int, policy: BodyLoadPolicy
) -> list[tuple[int, int, Action]]:
    """Hands near the ground with low hips, per player and period, from measured 25 Hz skeletons."""
    rows: list[tuple[int, int, int, str, float]] = con.execute(
        """WITH parts AS (
             SELECT player_id, period, timestamp_ms,
               TRY_CAST(json_extract_string(joints_json, '$.midHip.xyz[2]') AS DOUBLE) AS hip,
               unnest(['left', 'right']) AS side,
               unnest([TRY_CAST(json_extract_string(joints_json, '$.lWrist.xyz[2]') AS DOUBLE),
                       TRY_CAST(json_extract_string(joints_json, '$.rWrist.xyz[2]') AS DOUBLE)]) AS hand,
               unnest([TRY_CAST(json_extract_string(joints_json, '$.lWrist.p90_mae_cm') AS DOUBLE),
                       TRY_CAST(json_extract_string(joints_json, '$.rWrist.p90_mae_cm') AS DOUBLE)]) AS error_cm
             FROM pose_skeletons WHERE match_id = ? AND period IS NOT NULL AND joints_json <> 'null')
           SELECT player_id, period, timestamp_ms, side, hand FROM parts
           WHERE hand <= ? AND hip <= ? AND error_cm <= ? ORDER BY player_id, period, side, timestamp_ms""",
        [match_id, policy.hand_height_m, policy.low_hip_height_m, policy.max_position_error_cm],
    ).fetchall()
    series: dict[tuple[int, int, str], list[Hit]] = {}
    for player, period, timestamp, side, hand in rows:
        hit: Hit = Hit(timestamp_ms=timestamp, value=-hand, speed_mps=0.0, direction=(0.0, 0.0))
        series.setdefault((player, period, side), []).append(hit)
    found: list[tuple[int, int, Action]] = []
    for (player, period, side), hits in series.items():
        for group in group_hits(hits, policy.merge_gap_ms, policy.min_support_ms, POSE_SAMPLE_MS):
            peak: Hit = max(group, key=lambda hit: hit.value)
            action: Action = Action(
                kind="arm_support",
                level="elevated",
                start_ms=group[0].timestamp_ms,
                end_ms=group[-1].timestamp_ms + POSE_SAMPLE_MS,
                peak_ms=peak.timestamp_ms,
                peak_value=round(-peak.value, 2),
                unit="m",
                speed_mps=None,
                side="left" if side == "left" else "right",
                limbs=[side[0] + "UpperArm", side[0] + "Forearm"],
                knee_flexion_deg=None,
                shallow_knee=False,
            )
            found.append((player, period, action))
    return found


def match_body_load(
    con: duckdb.DuckDBPyConnection, match_id: int, policy: BodyLoadPolicy = BodyLoadPolicy()
) -> dict[str, object]:
    """Every potential-risk action of a match on the playback clock.

    Args:
        con: processed store.
        match_id: SkillCorner match id.
        policy: thresholds.

    Returns:
        Versioned actions in playback order, with thresholds and limitations.
    """
    clocks: Sequence[PeriodClock] = period_clocks(con, match_id)
    tracks: dict[tuple[int, int], list[Motion]] = {}
    for player, period, timestamp, vx, vy in con.execute(
        """SELECT player_id, period, timestamp_ms, vx_mps, vy_mps FROM player_kinematics_10hz
           WHERE match_id = ? AND velocity_window_detected AND vx_mps IS NOT NULL AND vy_mps IS NOT NULL
           ORDER BY player_id, period, timestamp_ms""",
        [match_id],
    ).fetchall():
        tracks.setdefault((player, period), []).append(Motion(timestamp_ms=timestamp, vx=vx, vy=vy))
    moving: list[tuple[int, int, Kind, list[Hit]]] = []
    for (player, period), samples in tracks.items():
        for kind, hits in movement_hits(samples, policy).items():
            shortest: int = policy.min_sprint_ms if kind == "sprint" else policy.min_action_ms
            moving.extend(
                (player, period, kind, group) for group in group_hits(hits, policy.merge_gap_ms, shortest, SAMPLE_MS)
            )
    peaks: list[tuple[int, int, int]] = sorted(
        {
            (player, period, max(group, key=lambda hit: hit.value).timestamp_ms)
            for player, period, kind, group in moving
            if kind != "sprint"
        }
    )
    skeletons: dict[tuple[int, int, int], dict[str, Joint]] = _peak_joints(
        con, match_id, peaks, policy.pose_tolerance_ms
    )
    found: list[tuple[int, int, Action]] = _support_actions(con, match_id, policy)
    for player, period, kind, group in moving:
        top: Hit = max(group, key=lambda hit: hit.value)
        joints: dict[str, Joint] = skeletons.get((player, period, top.timestamp_ms), {})
        leg: LegLoad = (
            LegLoad(side=None, knee_flexion_deg=None) if kind == "sprint" else loaded_leg(joints, top.direction, policy)
        )
        found.append((player, period, movement_action(kind, group, leg, policy)))
    actions: list[dict[str, object]] = []
    for player, period, action in found:
        start, end, peak = (to_clock(period, action[key], clocks) for key in ("start_ms", "end_ms", "peak_ms"))
        if start is not None and end is not None and peak is not None:
            actions.append(
                {
                    **action,
                    "player_id": player,
                    "period": period,
                    "start_clock_ms": start,
                    "end_clock_ms": end,
                    "peak_clock_ms": peak,
                }
            )
    actions.sort(key=lambda item: (str(item["start_clock_ms"]).zfill(9), str(item["player_id"]), str(item["kind"])))
    return {
        "metric_version": BODY_LOAD_VERSION,
        "kinematics_version": KINEMATICS_VERSION,
        "lineage": "EXPERIMENTAL",
        "match_id": match_id,
        "policy": asdict(policy),
        "actions": actions,
        "limitations": [
            "Flags demanding actions. It does not predict injuries: the data has no injury records to learn from.",
            "Thresholds are project settings, not medical limits.",
        ],
    }
