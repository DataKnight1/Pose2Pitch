"""Pass arcs keep SkillCorner's values and only move the time to the playback clock (match/pass_threat.py)."""

from pose2pitch.match.pass_threat import PassArc, pass_arcs
from pose2pitch.data.sync import PeriodClock


def _clocks() -> list[PeriodClock]:
    """Two periods; the second starts 10 s after the first ends on the playback clock."""
    return [
        PeriodClock(period=1, start_timestamp_ms=0, end_timestamp_ms=60_000, offset_ms=0),
        PeriodClock(period=2, start_timestamp_ms=60_000, end_timestamp_ms=120_000, offset_ms=10_000),
    ]


def _row(
    period: int | None,
    timestamp: int,
    outcome: str,
    reception: tuple[str, str] = ("", ""),
    side: str = "left_to_right",
) -> tuple[object, ...]:
    """One SQL row with text positions, as Dynamic Events stores them."""
    return (period, timestamp, "home", side, 7, 9, outcome, "0.031", "1.0", "2.0", "10.0", "-4.0", *reception)


def test_a_completed_pass_ends_at_the_reception_and_keeps_the_threat() -> None:
    arcs: list[PassArc] = pass_arcs([_row(1, 5_000, "successful", ("12.5", "-3.5"))], _clocks())
    assert arcs == [PassArc(5_000, "home", 7, 9, True, 0.031, 1.0, 2.0, 12.5, -3.5)]


def test_a_failed_pass_ends_where_the_target_stood() -> None:
    arcs: list[PassArc] = pass_arcs([_row(2, 70_000, "unsuccessful", ("12.5", "-3.5"))], _clocks())
    assert arcs[0].completed is False and (arcs[0].end_x, arcs[0].end_y) == (10.0, -4.0)
    assert arcs[0].clock_ms == 80_000


def test_passes_without_a_position_or_period_are_left_out_and_the_rest_sorted() -> None:
    missing: tuple[object, ...] = (1, 9_000, "away", "left_to_right", 3, 4, "successful", None, "", "", "", "", "", "")
    arcs: list[PassArc] = pass_arcs(
        [_row(1, 9_000, "successful"), missing, _row(None, 1_000, "successful"), _row(1, 2_000, "successful")],
        _clocks(),
    )
    assert [arc.clock_ms for arc in arcs] == [2_000, 9_000]
    assert arcs[1].threat == 0.031


def test_a_right_to_left_attack_is_turned_back_to_the_pitch() -> None:
    arcs: list[PassArc] = pass_arcs([_row(1, 5_000, "successful", ("12.5", "-3.5"), "right_to_left")], _clocks())
    assert (arcs[0].start_x, arcs[0].start_y, arcs[0].end_x, arcs[0].end_y) == (-1.0, -2.0, -12.5, 3.5)


def test_a_pass_without_an_attack_direction_is_left_out() -> None:
    assert pass_arcs([_row(1, 5_000, "successful", side="")], _clocks()) == []
