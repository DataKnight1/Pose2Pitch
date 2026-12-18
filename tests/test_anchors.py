"""Movement anchors (anchors_v1): uniqueness at phase boundaries, causality, grid-only pose joins."""

import importlib
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pipeline = importlib.import_module("process_data")

from pose2pitch.research.anchors import load_anchors


def build(con):
    """Build a minimal store with one player moving at 2 m/s, phases sharing a boundary frame, and pose rows."""
    pipeline.init_schema(con)
    con.execute("INSERT INTO players (match_id, player_id, team_id) VALUES (1, 7, 10)")
    con.execute("INSERT INTO teams (match_id, team_id, side) VALUES (1, 10, 'home')")
    for i in range(0, 41):  # 0..4 s at 10 Hz, moving 2 m/s along x
        ts = i * 100
        con.execute(
            (
                "INSERT INTO tracking_players (match_id, frame, timestamp_ms, period, player_id, x, y, is_detected) "
                "VALUES (1, ?, ?, 1, 7, ?, 0, TRUE)"
            ),
            [100 + i, ts, 0.2 * i],
        )
        con.execute(
            (
                "INSERT INTO tracking_ball (match_id, frame, timestamp_ms, period, possession_group) "
                "VALUES (1, ?, ?, 1, "
                "'home team')"
            ),
            [100 + i, ts],
        )
    # Two consecutive phases sharing boundary frame 110 (t = 1.0 s, an anchor time).
    con.execute("""INSERT INTO phases_of_play (match_id, row_number, start_frame,
        end_frame, period, phase_index, in_possession_phase)
                   VALUES (1, 1, 100, 110, 1, 0, 'build_up'), (1, 2, 110, 140, 1, 1, 'create')""")
    con.execute("""INSERT INTO pose_skeletons (match_id, pose_frame, timestamp_ms, period, player_id,
        joints_json, source_observation)
                   VALUES (1, 275, 1000, 1, 7, '{"neck":{"xyz":[0.2,0,1.5],"p90_mae_cm":5}}', 1),
                          (1, 275, 1000, 1, 7, '{"neck":{"xyz":[9,9,9],"p90_mae_cm":5}}', 2)""")


def test_anchor_rows_are_unique_at_shared_phase_boundaries_and_causal():
    with duckdb.connect(":memory:") as con:
        build(con)
        data = load_anchors(con, [1], [500, 1000], with_pose=True)
    keys = list(zip(data["timestamp_ms"].tolist(), data["horizon_ms"].tolist()))
    assert len(keys) == len(set(keys))
    at_boundary = data["timestamp_ms"] == 1000
    assert set(data["phase_in_possession"][at_boundary].tolist()) == {"create"}  # later phase owns the boundary
    assert all(abs(v - 2.0) < 1e-9 for v in data["vx"])  # causal velocity
    assert set(data["timestamp_ms"].tolist()) == {1000, 2000, 3000}  # 0 s lacks a full window; 4 s lacks targets
    first_obs = data["joints_json"][at_boundary][0]
    assert '"xyz":[0.2,0,1.5]' in first_obs  # duplicated observations: first by lineage
    assert data["in_possession"][0] is True


def test_off_grid_pose_rows_never_join():
    """The pose CTE keeps only grid timestamps (memory fix for full archives); results are unchanged."""
    with duckdb.connect(":memory:") as con:
        build(con)
        # 25 Hz neighbours of the 2 s anchor: off the 1 s grid, so they must not attach to anything
        con.execute("""INSERT INTO pose_skeletons (match_id, pose_frame, timestamp_ms, period, player_id,
            joints_json, source_observation)
                       VALUES (1, 299, 1960, 1, 7, '{"neck":{"xyz":[1,1,1],"p90_mae_cm":5}}', 3),
                              (1, 301, 2040, 1, 7, '{"neck":{"xyz":[2,2,2],"p90_mae_cm":5}}', 4)""")
        data = load_anchors(con, [1], [500], with_pose=True)
    joints = dict(zip(data["timestamp_ms"].tolist(), data["joints_json"].tolist()))
    assert joints[1000] is not None and joints[2000] is None and joints[3000] is None
