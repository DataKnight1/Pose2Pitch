"""Groups of similar defensive duels in one match, and each duel's closest neighbours (duel_clusters_v1).

A duel is a SkillCorner `on_ball_engagement`. It is described by what is known at its start, from the
causal 10 Hz kinematics (`kinematics_v1`) of the defender and the ball carrier: where the carrier is
(turned so that the carrier always attacks towards +x), how central the duel is, the distance between
the two players, the defender's speed, the speed at which the defender closes on the carrier and the
carrier's speed. The outcome is never a feature; it is only reported per group.

The groups are descriptive: k-means with a fixed seed on standardised features. They say which duels
looked alike, not that the situations are tactically the same.
"""

from __future__ import annotations

import math
from typing import NamedTuple, TypedDict

import duckdb
import numpy as np
from numpy.typing import NDArray

from pose2pitch.space.pitch_geometry import attack_sign

DUEL_CLUSTERS_VERSION: str = "duel_clusters_v1"
FEATURES: tuple[str, ...] = (
    "carrier_x_m",
    "carrier_width_m",
    "distance_m",
    "defender_speed_mps",
    "closing_speed_mps",
    "carrier_speed_mps",
)
GROUPS: int = 6
NEIGHBOURS: int = 6
SEED: int = 20261214
ITERATIONS: int = 60


class Duel(NamedTuple):
    """One engagement with its features at the start and its recorded outcome."""

    event_id: str
    features: tuple[float, ...]
    end_type: str | None
    lead_to_shot: bool


class Group(TypedDict):
    """One group of similar duels, described in plain words."""

    id: int
    label: str
    size: int
    centre: dict[str, float]
    regain_share: float
    shot_share: float


def describe(centre: dict[str, float]) -> str:
    """Plain-words label of a group centre, for example "Midfield, central: ..., carrier running"."""
    x: float = centre["carrier_x_m"]
    zone: str = "Carrier's own third" if x < -17.5 else "Midfield" if x < 17.5 else "Defenders' third"
    lane: str = "wide" if centre["carrier_width_m"] > 20 else "central"
    closing: float = centre["closing_speed_mps"]
    approach: str = "closing fast" if closing > 2.5 else "closing steadily" if closing > 1.0 else "holding position"
    distance: float = centre["distance_m"]
    gap: str = "within 3 m" if distance < 3 else "from 3-6 m" if distance < 6 else "from over 6 m"
    speed: float = centre["carrier_speed_mps"]
    pace: str = (
        "carrier sprinting"
        if speed > 5.5
        else "carrier running"
        if speed > 3.5
        else "carrier jogging"
        if speed > 1.5
        else "carrier nearly still"
    )
    return f"{zone}, {lane}: defender {approach} {gap}, {pace}"


def kmeans(points: NDArray[np.float64], groups: int, seed: int = SEED) -> NDArray[np.int64]:
    """Deterministic k-means (k-means++ start, fixed seed). Returns the group of every point."""
    rng: np.random.Generator = np.random.default_rng(seed)
    count: int = len(points)
    k: int = min(groups, count)
    centres: list[NDArray[np.float64]] = [points[int(rng.integers(count))]]
    while len(centres) < k:
        distances: NDArray[np.float64] = np.min(
            np.stack([np.sum((points - centre) ** 2, axis=1) for centre in centres]), axis=0
        )
        total: float = float(distances.sum())
        pick: int = int(rng.choice(count, p=distances / total)) if total > 0 else int(rng.integers(count))
        centres.append(points[pick])
    centre_array: NDArray[np.float64] = np.stack(centres)
    labels: NDArray[np.int64] = np.zeros(count, dtype=np.int64)
    for _ in range(ITERATIONS):
        squared: NDArray[np.float64] = np.sum((points[:, None, :] - centre_array[None, :, :]) ** 2, axis=2)
        updated: NDArray[np.int64] = np.argmin(squared, axis=1).astype(np.int64)
        moved: bool = bool(np.any(updated != labels))
        labels = updated
        for index in range(k):
            members: NDArray[np.float64] = points[labels == index]
            if len(members):
                centre_array[index] = members.mean(axis=0)
        if not moved:
            break
    return labels


def group_duels(duels: list[Duel]) -> dict[str, object]:
    """Groups, plain-words labels and each duel's closest neighbours.

    Args:
        duels: engagements with complete features. Fewer than two give no groups.

    Returns:
        `groups` (id, label, size, centre in original units, regain and shot shares) and `duels`
        (group and closest neighbours per event id, nearest first).
    """
    if len(duels) < 2:
        return {"groups": [], "duels": {}}
    values: NDArray[np.float64] = np.asarray([duel.features for duel in duels], dtype=float)
    mean: NDArray[np.float64] = values.mean(axis=0)
    spread: NDArray[np.float64] = values.std(axis=0)
    spread[spread == 0] = 1.0
    points: NDArray[np.float64] = (values - mean) / spread
    labels: NDArray[np.int64] = kmeans(points, GROUPS)
    groups: list[Group] = []
    for index in sorted(set(labels.tolist())):
        members: list[int] = [i for i, label in enumerate(labels.tolist()) if label == index]
        centre: dict[str, float] = {
            name: round(float(values[members, column].mean()), 2) for column, name in enumerate(FEATURES)
        }
        regains: int = sum(1 for i in members if (duels[i].end_type or "").endswith("regain"))
        shots: int = sum(1 for i in members if duels[i].lead_to_shot)
        groups.append(
            {
                "id": int(index),
                "label": describe(centre),
                "size": len(members),
                "centre": centre,
                "regain_share": round(regains / len(members), 3),
                "shot_share": round(shots / len(members), 3),
            }
        )
    squared: NDArray[np.float64] = np.sum((points[:, None, :] - points[None, :, :]) ** 2, axis=2)
    neighbours: dict[str, dict[str, object]] = {}
    for i, duel in enumerate(duels):
        order: list[int] = [int(j) for j in np.argsort(squared[i], kind="stable") if int(j) != i][:NEIGHBOURS]
        neighbours[duel.event_id] = {"group": int(labels[i]), "neighbours": [duels[j].event_id for j in order]}
    return {"groups": groups, "duels": neighbours}


def load_duels(con: duckdb.DuckDBPyConnection, match_id: int) -> tuple[list[Duel], int]:
    """Engagements of one match with complete features, and how many were left out for missing ones."""
    rows: list[tuple[object, ...]] = con.execute(
        """WITH duels AS (
             SELECT e.event_id, e.period, e.timestamp_ms // 100 * 100 AS t, e.player_id AS defender,
                    TRY_CAST(json_extract_string(e.raw_json, '$.player_in_possession_id') AS BIGINT) AS carrier,
                    e.attacking_side, json_extract_string(e.raw_json, '$.end_type') AS end_type,
                    COALESCE(json_extract_string(e.raw_json, '$.lead_to_shot') = 'True', FALSE) AS shot
             FROM dynamic_events e
             WHERE e.match_id = ? AND e.event_type = 'on_ball_engagement' AND e.period IS NOT NULL)
           SELECT d.event_id, d.attacking_side, d.end_type, d.shot,
                  a.x_m, a.y_m, a.vx_mps, a.vy_mps, b.x_m, b.y_m, b.vx_mps, b.vy_mps
           FROM duels d
           LEFT JOIN player_kinematics_10hz a ON a.match_id = ? AND a.period = d.period
             AND a.timestamp_ms = d.t AND a.player_id = d.defender
           LEFT JOIN player_kinematics_10hz b ON b.match_id = ? AND b.period = d.period
             AND b.timestamp_ms = d.t AND b.player_id = d.carrier
           ORDER BY d.event_id""",
        [match_id, match_id, match_id],
    ).fetchall()
    duels: list[Duel] = []
    missing: int = 0
    for event_id, side, end_type, shot, *numbers in rows:
        sign: int | None = attack_sign(None if side is None else str(side))
        values: list[float | None] = [None if v is None else float(str(v)) for v in numbers]
        if sign is None or any(v is None or not math.isfinite(v) for v in values):
            missing += 1
            continue
        dx, dy, dvx, dvy, cx, cy, cvx, cvy = (float(v or 0.0) for v in values)
        gap_x, gap_y = cx - dx, cy - dy
        distance: float = math.hypot(gap_x, gap_y)
        closing: float = (
            (dvx * gap_x + dvy * gap_y) / distance - (cvx * gap_x + cvy * gap_y) / distance if distance else 0.0
        )
        # The defender's team attacks towards `sign`, so the carrier attacks the other way: turn that to +x.
        duels.append(
            Duel(
                event_id=str(event_id),
                features=(-sign * cx, abs(cy), distance, math.hypot(dvx, dvy), closing, math.hypot(cvx, cvy)),
                end_type=None if end_type is None else str(end_type),
                lead_to_shot=bool(shot),
            )
        )
    return duels, missing


def match_duel_clusters(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, object]:
    """The duel groups of one match as the API serves them."""
    duels, missing = load_duels(con, match_id)
    grouped: dict[str, object] = group_duels(duels)
    return {
        "metric_version": DUEL_CLUSTERS_VERSION,
        "match_id": match_id,
        "lineage": "DERIVED (kinematics_v1 at the engagement start; descriptive grouping)",
        "features": list(FEATURES),
        "duels_grouped": len(duels),
        "duels_left_out": missing,
        **grouped,
        "limitations": [
            "Groups say which duels looked alike at their start, not that they are tactically the same.",
            "Duels without tracking for both players at the start are left out.",
        ],
    }
