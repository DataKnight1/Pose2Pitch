"""The committed simulation calibration holds aggregates only, and the guard refuses row-level keys."""

import json
import re
from pathlib import Path

import pytest

from scripts.portal.calibrate_simulation import (
    CALIBRATION_VERSION,
    DEFAULT_OUT,
    MAX_LIST,
    JsonValue,
    assert_aggregate_only,
    quantile_map,
    round_value,
)
from scripts.portal.portal_simulation import Params, Quantiles, load_calibration

ROW_LEVEL = re.compile(r"(^|_)(id|ids|name|names|timestamp|timestamps|frame|frames|clock)(_|$)", re.IGNORECASE)


def walk(value: JsonValue, path: str = "") -> list[tuple[str, JsonValue]]:
    """Every (dotted key, value) pair of a nested JSON document."""
    pairs: list[tuple[str, JsonValue]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            location: str = f"{path}.{key}" if path else key
            pairs.append((location, item))
            pairs.extend(walk(item, location))
    elif isinstance(value, list):
        for item in value:
            pairs.extend(walk(item, path))
    return pairs


def test_committed_calibration_has_no_identifier_name_or_timestamp_keys():
    document: dict[str, JsonValue] = json.loads(Path(DEFAULT_OUT).read_text(encoding="utf-8"))
    assert document["calibration_version"] == CALIBRATION_VERSION
    keys: list[str] = [path.rsplit(".", 1)[-1] for path, _ in walk(document)]
    assert keys and not [key for key in keys if ROW_LEVEL.search(key)]
    assert_aggregate_only(document)


def test_committed_calibration_values_are_small_aggregates():
    """No long lists, no SkillCorner-sized identifiers and no clock strings anywhere in the file."""
    text: str = Path(DEFAULT_OUT).read_text(encoding="utf-8")
    document: JsonValue = json.loads(text)
    for path, value in walk(document):
        if isinstance(value, list):
            assert len(value) <= MAX_LIST, path
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            assert abs(value) < 10_000, path
        if isinstance(value, str):
            assert not re.search(r"\d{1,2}:\d{2}", value), path
    assert len(text) < 64_000


@pytest.mark.parametrize(
    "document",
    [
        {"player_id": 1},
        {"kinematics": {"midfielder": {"team_id": 3}}},
        {"events": {"count": 2}},
        {"pose": [{"timestamp_ms": 40}]},
        {"summary": {"short_name": "x"}},
        {"frames": 3},
        {"match_id": 5},
    ],
)
def test_guard_refuses_row_level_keys(document):
    with pytest.raises(ValueError, match="Row-level key"):
        assert_aggregate_only(document)


def test_guard_refuses_long_lists_and_accepts_aggregates():
    with pytest.raises(ValueError, match="List too long"):
        assert_aggregate_only({"posture_by_speed": list(range(MAX_LIST + 1))})
    assert_aggregate_only({"passes_per_min": 9.3, "subtype_shares": {"coming_short": 0.13}, "levels": [0.1, 0.5]})


def test_rounding_and_quantile_labels_are_deterministic():
    assert round_value(float("nan")) is None
    assert round_value(-0.00001) == 0.0
    assert quantile_map([1, 2, 3, 4, 5, 6, 7.123456]) == {
        "p10": 1,
        "p25": 2,
        "p50": 3,
        "p75": 4,
        "p90": 5,
        "p95": 6,
        "p99": 7.1235,
    }
    assert quantile_map(None) == {}


def test_inverse_distribution_interpolates_and_extends_tails():
    quantiles: Quantiles = Quantiles(
        {"p10": 1.0, "p25": 2.0, "p50": 4.0, "p75": 6.0, "p90": 8.0, "p95": 9.0, "p99": 10.0}
    )
    assert quantiles.at(0.5) == pytest.approx(4.0)
    assert quantiles.at(0.375) == pytest.approx(3.0)
    assert quantiles.at(0.0) >= 0.0
    assert 10.0 < quantiles.at(1.0) <= 12.6
    with pytest.raises(ValueError):
        Quantiles({"p50": 1.0})


def test_committed_calibration_drives_the_simulation_parameters():
    """Every section the simulation reads is present and physically plausible."""
    params: Params = Params.from_calibration(load_calibration())
    assert set(params.movement) >= {"goalkeeper", "full_back", "central_defender", "midfielder", "center_forward"}
    for movement in params.movement.values():
        assert 2.0 < movement.cruise_mps < movement.vmax_mps < 11.0
        assert 2.0 < movement.amax_mps2 < 9.0 and 2.0 < movement.dmax_mps2 < 9.0
    assert {"in_possession", "out_of_possession"} <= set(params.anchors)
    assert 0.5 < params.pass_completion < 1.0 and 5.0 < params.pass_speed_mps < 25.0
    assert len(params.joint_error) == 21 and 0.3 < params.segment["thigh_m"].at(0.5) < 0.5
    assert params.lean_by_speed and params.phase_pairs["create"]
