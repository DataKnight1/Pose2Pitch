"""Bounded pose playback reads: joint normalization, windows and 25 Hz retention."""

import json
import duckdb
import pytest
from contextlib import contextmanager

from pose2pitch.data.pose_playback import METRICS, normalized_joints, pose_window, pose_at


def test_joint_normalization_preserves_missing():
    assert normalized_joints("{broken") == {}
    assert normalized_joints({"neck": {"xyz": [1.123456789, 2, 3], "p90_mae_cm": 60}}) == {"neck": [1.123456789, 2, 3]}
    assert normalized_joints(
        {"neck": [1, 2, 3], "lHip": [1, None, 3], "rHip": [True, 2, 3], "nose": [1, float("nan"), 3]}
    ) == {"neck": [1, 2, 3]}


def test_window_period_quality_lineage_and_bounds():
    with duckdb.connect(":memory:") as con:
        con.execute(
            (
                "CREATE TABLE pose_skeletons (match_id BIGINT, player_id BIGINT, period INT, timestamp_ms BIGINT, "
                "pose_frame BIGINT, joints_json VARCHAR, source_observation BIGINT)"
            )
        )
        con.execute(
            (
                "CREATE TABLE pose_metrics (match_id BIGINT, player_id BIGINT, period INT, timestamp_ms BIGINT, "
                "pose_frame BIGINT, "
            )
            + ",".join(f"{name} DOUBLE" for name in METRICS)
            + ", source_observation BIGINT)"
        )
        joint = json.dumps({"neck": [1, 2, 3]})
        for timestamp in [600, 800, 1000, 1200, 1400, 1600]:
            con.execute(
                "INSERT INTO pose_skeletons VALUES (1925299, 7, 1, ?, ?, ?, ?)",
                [timestamp, timestamp // 40, joint, timestamp // 40],
            )
        con.execute(
            "INSERT INTO pose_metrics VALUES (1925299,7,1,1000,25," + ",".join("?" for _ in METRICS) + ",?)",
            list(range(len(METRICS))) + [25],
        )
        con.execute(
            "INSERT INTO pose_metrics VALUES (1925299,7,2,1000,25," + ",".join("?" for _ in METRICS) + ",?)",
            [99] * len(METRICS) + [999],
        )
        samples = pose_window(con, 1925299, 1000, 1200)
        assert [s["timestamp_ms"] for s in samples] == [800, 1000, 1200, 1400]
        assert samples[1]["pose"]["pose_confidence"] == 8
        assert samples[0]["pose"]["pose_confidence"] is None
        assert samples[1]["skeleton"] == {"neck": [1, 2, 3]}
        snapshot = pose_at(con, 1925299, 7, 1100, 1)
        assert snapshot["skeleton_timestamp_ms"] == 1000
        assert snapshot["skeleton_age_ms"] == 100
        assert snapshot["pose"]["timestamp_ms"] == 1000
        assert snapshot["pose"]["pose_confidence"] == 8
        assert pose_at(con, 1925299, 7, 1000, 2)["skeleton"] is None
        assert pose_at(con, 1925299, 7, 1800, 1)["skeleton"] is None
        with pytest.raises(KeyError):
            pose_window(con, 999000, 0, 1000)


def test_timeline_retains_every_25hz_observation(monkeypatch):
    from pose2pitch.data import services

    with duckdb.connect(":memory:") as con:
        con.execute(
            (
                "CREATE TABLE pose_metrics (match_id BIGINT,player_id BIGINT,period INT,timestamp_ms BIGINT,"
                "left_knee_deg "
                "DOUBLE,right_knee_deg DOUBLE,stance_width_m DOUBLE,pose_confidence DOUBLE,trunk_lean_deg DOUBLE)"
            )
        )
        con.executemany(
            "INSERT INTO pose_metrics VALUES (1925299,7,1,?,90,90,0.5,80,5)", [(t,) for t in range(0, 1001, 40)]
        )
        # Same match-clock times in period 2 must never leak into a period-1 timeline.
        con.executemany(
            "INSERT INTO pose_metrics VALUES (1925299,7,2,?,90,90,0.5,80,5)", [(t,) for t in range(0, 1001, 40)]
        )
        con.execute("CREATE TABLE tracking_ball (match_id BIGINT, frame BIGINT, period INT, timestamp_ms BIGINT)")
        con.executemany(
            "INSERT INTO tracking_ball VALUES (1925299, ?, ?, ?)",
            [(10, 1, 0), (20, 1, 2000), (30, 2, 0), (40, 2, 2000)],
        )

        @contextmanager
        def connect():
            """Stand-in for `services.connect` that yields the test store."""
            yield con

        monkeypatch.setattr(services, "connect", connect)
        services._CLOCK_CACHE.clear()
        timeline = services.player_timeline(1925299, 7, 1000, 1000, period=1)
        assert [p["timestamp_ms"] for p in timeline["points"]] == list(range(0, 1001, 40))
        assert timeline["sampling"] == "all_observations"
        assert timeline["period"] == 1 and timeline["period_resolution"] == "explicit"
        assert all(p["readiness"] == p["stance_score"] for p in timeline["points"])
        second = services.player_timeline(1925299, 7, 1000, 1000, period=2)
        assert {p["clock_ms"] for p in second["points"]}.isdisjoint({p["clock_ms"] for p in timeline["points"]})
        services._CLOCK_CACHE.clear()
