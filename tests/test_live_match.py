"""Live ledger (live_match_v1) and the API of the match layers."""

import pytest
from fastapi.testclient import TestClient

from pose2pitch.match.live_match import PossessionRow, possession_ticks, step_series
from pose2pitch.data.sync import build_period_clocks, to_clock
from test_episodes import M, store  # noqa: F401  (synthetic processed store)

CLOCKS = build_period_clocks([(1, 0, 60_000), (2, 45_000, 90_000)])


def possession(**changes: object) -> PossessionRow:
    """A completed home pass, with changes."""
    base = PossessionRow(
        period=1,
        timestamp_ms=1000,
        side="home",
        player_id=7,
        end_type="pass",
        pass_outcome="successful",
        lead_to_goal=False,
        targeted_threat=0.04,
    )
    return base._replace(**changes)


def test_passes_shots_goals_and_threat_come_from_the_possession_end():
    ticks = possession_ticks(
        [
            possession(),
            possession(pass_outcome="unsuccessful", targeted_threat=None),
            possession(end_type="shot", pass_outcome=None, lead_to_goal=True),
            possession(end_type="clearance", pass_outcome=None),
        ],
        CLOCKS,
    )
    assert [(tick.kind, tick.value) for tick in ticks] == [
        ("pass", 1.0),
        ("threat", 0.04),
        ("pass", 0.0),
        ("shot", 1.0),
        ("goal", 1.0),
    ]


def test_a_pass_that_led_to_a_goal_is_not_counted_as_a_goal():
    assert "goal" not in [tick.kind for tick in possession_ticks([possession(lead_to_goal=True)], CLOCKS)]


def test_running_totals_follow_the_playback_clock_across_periods():
    times, totals = step_series([(2, 45_000, "away", 2.0), (1, 0, "home", 3.0), (1, 5000, "home", 1.0)], CLOCKS)
    assert times == [5000, 10_000, to_clock(2, 50_000, CLOCKS)]
    assert totals == {"home": [3.0, 4.0, 4.0], "away": [0.0, 0.0, 2.0]}


@pytest.fixture
def client(store):  # noqa: F811
    """API client on the synthetic store."""
    from pose2pitch.api.server import app

    return TestClient(app)


def test_layer_endpoints_are_versioned_and_bounded(client):
    ledger = client.get(f"/api/matches/{M}/live").json()
    assert ledger["metric_version"] == "live_match_v1"
    assert ledger["ticks"] == sorted(ledger["ticks"], key=lambda tick: tick[0])
    assert len(ledger["distance_m"]["clock_ms"]) == len(ledger["distance_m"]["home"])
    load = client.get(f"/api/matches/{M}/body-load").json()
    assert load["metric_version"] == "body_load_v1" and isinstance(load["actions"], list)
    assert any("does not predict injuries" in text for text in load["limitations"])
    surface = client.get("/api/threat-surface").json()
    assert surface["status"] == "unavailable" and surface["maximum"] is None
    assert len(surface["cells"]) == surface["columns"] * surface["rows"]


def test_control_window_reports_the_attack_direction(client):
    body = client.get(f"/api/matches/{M}/pitch-control?start_clock_ms=0&duration_ms=4000").json()
    known = [frame for frame in body["frames"] if frame["control"]]
    assert known and all(len(frame["control"]) == body["columns"] * body["rows"] for frame in known)
    # The fixture's away team has the ball and attacks left to right in period 1.
    assert {(frame["attacking_side"], frame["attack_sign"]) for frame in known} == {("away", 1)}


@pytest.mark.parametrize("query", ["duration_ms=90000", "step_ms=150", "start_clock_ms=-1"])
def test_control_window_rejects_unbounded_requests(client, query):
    base = "" if "start_clock_ms" in query else "start_clock_ms=0&"
    response = client.get(f"/api/matches/{M}/pitch-control?{base}{query}")
    assert response.status_code == 422 and response.json()["error"]["code"]


def test_unknown_match_is_a_stable_404(client):
    for name in ("live", "body-load", "pitch-control?start_clock_ms=0"):
        assert client.get(f"/api/matches/42/{name}").status_code == 404
