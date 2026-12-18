"""Store validation (scripts/pipeline/validate_data.py): strict and partial pose, contract violations."""

import importlib
import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pipeline = importlib.import_module("process_data")
validator = importlib.import_module("validate_data")


def build_store(path: Path, *, pose_role: str | None = "bodypose", fabricate=False, duplicate=False, leak_epv=False):
    """Build a minimal store that is valid, or that breaks one rule of the contract on request."""
    con = duckdb.connect(str(path))
    pipeline.init_schema(con)
    for match_id in validator.CFG["matches"]:
        con.execute("INSERT INTO matches (match_id, source_kind) VALUES (?, 'skillcorner')", [match_id])
        con.execute("INSERT INTO players (match_id, player_id, team_id) VALUES (?, 7, 1)", [match_id])
        rows = [(match_id, 10 + i, i * 100, 1) for i in range(5)] + [(match_id, 20 + i, i * 100, 2) for i in range(5)]
        con.executemany("INSERT INTO tracking_ball (match_id, frame, timestamp_ms, period) VALUES (?, ?, ?, ?)", rows)
        con.executemany(
            (
                "INSERT INTO tracking_players (match_id, frame, timestamp_ms, period, player_id, x, y) "
                "VALUES (?, ?, ?, "
                "?, 7, 0, 0)"
            ),
            rows,
        )
        if fabricate:
            con.execute(
                "INSERT INTO tracking_ball (match_id, frame, timestamp_ms, period) VALUES (?, 0, 0, NULL)", [match_id]
            )
        if duplicate:
            con.execute(
                "INSERT INTO tracking_ball (match_id, frame, timestamp_ms, period) VALUES (?, 99, 0, 1)", [match_id]
            )
        con.execute(
            """INSERT INTO dynamic_events (match_id, row_number, event_type, period, epv_total)
                       VALUES (?, 1, ?, 1, ?)""",
            [match_id, "passing_option" if leak_epv else "player_possession", 0.1],
        )
        if pose_role:
            con.execute("INSERT INTO source_files (match_id, role) VALUES (?, ?)", [match_id, pose_role])
            con.execute(
                """INSERT INTO pose_skeletons (match_id, pose_frame, timestamp_ms, period, player_id,
                    joints_json, source_observation)
                           VALUES (?, 25, 0, 1, 7, '{"neck":[0,0,1]}', 1)""",
                [match_id],
            )
            con.execute(
                """INSERT INTO pose_metrics (match_id, pose_frame, timestamp_ms, period, player_id,
                    pose_confidence, source_observation)
                           VALUES (?, 25, 0, 1, 7, 50, 1)""",
                [match_id],
            )
            con.execute("INSERT INTO pose_source_frames VALUES (?, 'm.jsonl', 1, '{}')", [match_id])
    con.close()
    return path


def test_valid_full_store_passes(tmp_path):
    report = validator.validate(build_store(tmp_path / "ok.duckdb"))
    assert report.failures == [] and report.warnings == []


def test_partial_pose_fails_strict_and_warns_when_explicitly_allowed(tmp_path):
    db = build_store(tmp_path / "partial.duckdb", pose_role="bodypose_sample")
    assert any("pose status 'sample'" in f for f in validator.validate(db).failures)
    allowed = validator.validate(db, allow_partial_pose=True)
    assert allowed.failures == [] and len(allowed.warnings) == 2


@pytest.mark.parametrize(
    "flag,needle",
    [
        ("fabricate", "fabricated timestamp"),
        ("duplicate", "duplicated (period, timestamp_ms)"),
        ("leak_epv", "non-possession events carry EPV"),
    ],
)
def test_contract_violations_are_detected(tmp_path, flag, needle):
    db = build_store(tmp_path / f"{flag}.duckdb", **{flag: True})
    assert any(needle in f for f in validator.validate(db).failures)


def test_missing_database_fails(tmp_path):
    assert validator.validate(tmp_path / "absent.duckdb").failures
    assert validator.main(["--database", str(tmp_path / "absent.duckdb")]) == 1
