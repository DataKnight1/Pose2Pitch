"""Duel groups are deterministic, use only start features and find the closest duels (match/duel_clusters.py)."""

import numpy as np
from numpy.typing import NDArray

from pose2pitch.match.duel_clusters import Duel, describe, group_duels, kmeans


def _duels() -> list[Duel]:
    """Two clearly separated families of synthetic duels."""
    near: list[Duel] = [
        Duel(f"a{i}", (40.0 + i * 0.1, 5.0, 2.0, 6.0, 4.0, 3.0), "direct_regain", i == 0) for i in range(5)
    ]
    far: list[Duel] = [Duel(f"b{i}", (-40.0 - i * 0.1, 30.0, 9.0, 1.0, 0.2, 5.0), "pass", False) for i in range(5)]
    return near + far


def test_kmeans_is_deterministic_and_separates_clear_families() -> None:
    points: NDArray[np.float64] = np.asarray([[0.0, 0.0], [0.1, 0.0], [10.0, 10.0], [10.1, 10.0]])
    first: NDArray[np.int64] = kmeans(points, 2)
    assert first.tolist() == kmeans(points, 2).tolist()
    assert first[0] == first[1] != first[2] == first[3]


def test_neighbours_come_from_the_same_family_and_exclude_the_duel_itself() -> None:
    grouped = group_duels(_duels())
    duels = grouped["duels"]
    assert isinstance(duels, dict)
    neighbours: list[str] = duels["a0"]["neighbours"]
    assert "a0" not in neighbours and all(name.startswith("a") for name in neighbours[:4])
    assert duels["a0"]["group"] != duels["b0"]["group"]


def test_groups_report_outcomes_without_using_them() -> None:
    groups = group_duels(_duels())["groups"]
    assert isinstance(groups, list)
    near = [g for g in groups if g["centre"]["carrier_x_m"] > 0]
    assert near and all(g["regain_share"] == 1.0 for g in near)
    assert round(sum(g["shot_share"] * g["size"] for g in groups)) == 1
    flipped = [d._replace(end_type="pass", lead_to_shot=False) for d in _duels()]
    assert [d["group"] for d in group_duels(flipped)["duels"].values()] == [
        d["group"] for d in group_duels(_duels())["duels"].values()
    ]


def test_labels_name_zone_lane_approach_and_gap() -> None:
    label: str = describe(
        {
            "carrier_x_m": 30.0,
            "carrier_width_m": 25.0,
            "closing_speed_mps": 3.0,
            "distance_m": 2.0,
            "carrier_speed_mps": 4.0,
        }
    )
    assert label == "Defenders' third, wide: defender closing fast within 3 m, carrier running"


def test_too_few_duels_give_no_groups() -> None:
    assert group_duels(_duels()[:1]) == {"groups": [], "duels": {}}
