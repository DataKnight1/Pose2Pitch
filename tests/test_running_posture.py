"""Running distributions exclude unsupported observations and retain measured examples."""

import duckdb
from fastapi.testclient import TestClient

from pose2pitch.body.running_posture import running_modes
from test_episodes import M, store  # noqa: F401


def test_paired_modes_and_gaps():
    """Both angles are needed. Confidence and timing gate the numerator only."""
    row = dict(
        period=2,
        timestamp_ms=100,
        pose_timestamp_ms=80,
        speed_mps=5.5,
        pose_confidence=50,
        left_knee_deg=160,
        right_knee_deg=140,
        trunk_lean_deg=19.99,
        source_observation=1,
    )
    result = running_modes(
        [
            row,
            {**row, "period": 1, "trunk_lean_deg": 20},
            {**row, "speed_mps": 7, "left_knee_deg": None},
            {**row, "speed_mps": 8, "pose_confidence": 49},
            {**row, "speed_mps": 9, "pose_timestamp_ms": 121},
            {**row, "speed_mps": 13},
        ]
    )
    assert result["sprint"] == {"steps": 3, "usable": 0, "count": 0, "example": None}
    example = result["hsr"]["example"]
    assert example["period"] == 1 and example["lean_bin_deg"] == 20 and example["bend_bin_deg"] == 30
    assert running_modes([row, {**row, "speed_mps": 7}])["sprint"]["example"]["lean_bin_deg"] == 10


def test_running_api(store):  # noqa: F811
    """A real fixture roster returns both bands. Unknown players are rejected."""
    from pose2pitch.api.server import app

    client = TestClient(app)
    player = client.get(f"/api/matches/{M}/meta").json()["players"][0]["player_id"]
    path = f"/api/matches/{M}/players"
    payload = client.get(f"{path}/{player}/running-posture").json()
    assert payload["metric_version"] == "running_posture_v1"
    assert set(payload["bands"]) == {"hsr", "sprint"}
    assert client.get(f"{path}/-1/running-posture").status_code == 404


def test_alignment_tie_and_period_boundary(store):  # noqa: F811
    """Equal offsets prefer the earlier measured pose. The overlapping half cannot supply pose."""
    from pose2pitch.data.services import player_running_posture

    with duckdb.connect(str(store)) as con:
        player = con.execute("SELECT min(player_id) FROM players WHERE match_id=?", [M]).fetchone()[0]
        con.execute("DELETE FROM tracking_players WHERE player_id=?", [player])
        con.execute("DELETE FROM pose_metrics WHERE player_id=?", [player])
        con.execute(
            """
            INSERT INTO tracking_players (match_id, player_id, period, timestamp_ms, x, y)
            SELECT ?, ?, period, t, x, 0 FROM (VALUES
                (1, 2700000, 0), (1, 2700100, 0.6), (2, 2700000, 0), (2, 2700100, 0.8)
            ) steps(period,t,x)
        """,
            [M, player],
        )
        con.execute(
            """
            INSERT INTO pose_metrics (match_id, player_id, period, timestamp_ms, trunk_lean_deg,
                left_knee_deg, right_knee_deg, pose_confidence, source_observation)
            SELECT ?, ?, 1, t, lean, 145, 145, 75, t FROM (VALUES
                (2700080, 15), (2700120, 35)
            ) samples(t,lean)
        """,
            [M, player],
        )
    bands = player_running_posture(M, player)["bands"]
    assert bands["hsr"]["steps"] == bands["hsr"]["usable"] == 1
    assert bands["hsr"]["example"]["lean_bin_deg"] == 10
    assert bands["hsr"]["example"]["pose_timestamp_ms"] == 2700080
    assert bands["sprint"]["steps"] == 1 and bands["sprint"]["example"] is None


def test_review_demand_counts_exclude_equality(store):  # noqa: F811
    """Strict display counts and legacy review inputs use the same steps."""
    from pose2pitch.data.services import performance_review

    with duckdb.connect(str(store)) as con:
        player = con.execute("SELECT min(player_id) FROM players WHERE match_id=?", [M]).fetchone()[0]
        con.execute("DELETE FROM tracking_players WHERE player_id=?", [player])
        con.executemany(
            "INSERT INTO tracking_players (match_id, player_id, period, timestamp_ms, x, y) VALUES (?, ?, 1, ?, ?, 0)",
            [(M, player, i * 100, x) for i, x in enumerate([0, 0, 0.035, 0.035, 0.071, 0.071])],
        )
    review = performance_review(M)
    row = next(p for p in review["players"] if p["player_id"] == player)
    assert review["demand_metric_version"] == "demand_samples_v1"
    assert row["demand_accel_count"] == row["demand_decel_count"] == 1
    assert row["high_accel_count"] == row["high_decel_count"] == 2
