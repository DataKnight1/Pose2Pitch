"""Full-resolution pose ingestion: retention, malformed sources and transactional rebuilds."""

import importlib
import json
import sys
import zipfile
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pipeline = importlib.import_module("process_data")


def archive_at(tmp_path, members):
    """Write a pose archive with the given JSONL members and return its path."""
    path = tmp_path / "pose.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, records in members.items():
            archive.writestr(name, "".join(json.dumps(row) + "\n" for row in records))
    return path


def test_every_frame_player_joint_and_uncertainty_retained(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    joint = {"xyz": [1.123456789, 2.987654321, 0.000000123], "p90_mae_cm": 65.123456, "extra": "retain\tthis"}
    records = [
        {
            "frame": frame,
            "timestamp": f"00:00:00.{frame*40:03}",
            "period": 1,
            "player_data": [
                {"player_id": 7, "joints": {"neck": joint, "nose": None}},
                {"player_id": 8, "joints": None},
            ],
            "unknown": "keep",
        }
        for frame in [1, 2, 3, 4, 5]
    ]
    empty = {"frame": 6, "period": 1, "player_data": []}
    archive = archive_at(tmp_path, {"first.jsonl": records, "second.jsonl": [empty]})
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        assert pipeline.ingest_pose(con, 1925299, archive) == (5, 10)
        rows = con.execute(
            "SELECT pose_frame,joints_json FROM pose_skeletons WHERE player_id=7 ORDER BY pose_frame"
        ).fetchall()
        assert [row[0] for row in rows] == [1, 2, 3, 4, 5]
        assert all(json.loads(row[1]) == {"neck": joint, "nose": None} for row in rows)
        assert con.execute("SELECT COUNT(*) FROM pose_skeletons WHERE joints_json='null'").fetchone()[0] == 5
        source = con.execute("SELECT raw_json FROM pose_source_frames ORDER BY source_member,source_line").fetchall()
        assert [json.loads(row[0]) for row in source] == records + [empty]


def test_bad_source_is_reported_not_silently_discarded(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    archive = tmp_path / "invalid.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("poses.jsonl", '{"frame":1,"player_data":[]}\n{bad json\n')
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        with pytest.raises(ValueError, match=r"poses.jsonl.*2"):
            pipeline.ingest_pose(con, 1925299, archive)
        assert con.execute("SELECT COUNT(*) FROM pose_skeletons").fetchone()[0] == 0


def test_null_frame_and_partial_joint_are_not_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    joints = {"neck": {"xyz": [1, None, 3], "p90_mae_cm": 80}, "unknownJoint": [1, 2, 3]}
    archive = archive_at(
        tmp_path,
        {
            "poses.jsonl": [
                {"timestamp": "00:00:01.04", "period": 1, "players": [{"player_id": 7, "joints": joints}]},
                {"frame": 27, "period": 1, "player_data": [{"player_id": 7, "joints": {}}]},
            ]
        },
    )
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        assert pipeline.ingest_pose(con, 1925299, archive) == (1, 2)
        row = con.execute(
            "SELECT pose_frame,timestamp_ms,joints_json FROM pose_skeletons WHERE pose_frame IS NULL"
        ).fetchone()
        assert row[:2] == (None, 1040)
        assert json.loads(row[2]) == joints


def test_rebuild_rolls_back_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    folder = tmp_path / "data" / "raw" / "1925299"
    folder.mkdir(parents=True)
    archive = folder / "1925299_bodypose.jsonl.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("poses.jsonl", '{"frame":1,"period":1,"player_data":[{"player_id":7,"joints":{"neck":[1,2,3]}}]}\n')
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        con.execute("INSERT INTO matches (match_id) VALUES (1925299)")
        pipeline.rebuild_pose(con, 1925299)
        expected = con.execute("SELECT * FROM pose_skeletons").fetchall()
        pipeline.rebuild_pose(con, 1925299)
        assert con.execute("SELECT * FROM pose_skeletons").fetchall() == expected
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("poses.jsonl", "{broken")
        with pytest.raises(ValueError):
            pipeline.rebuild_pose(con, 1925299)
        assert con.execute("SELECT * FROM pose_skeletons").fetchall() == expected
        assert con.execute("SELECT COUNT(*) FROM pose_source_frames").fetchone()[0] == 1


def test_source_audit_detects_payload_tampering(tmp_path, monkeypatch):
    from audit_pose_retention import audit_match

    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    archive = archive_at(
        tmp_path,
        {
            "poses.jsonl": [
                {
                    "frame": 1,
                    "period": 1,
                    "player_data": [{"player_id": 7, "joints": {"neck": {"xyz": [1, 2, 3], "p90_mae_cm": 8}}}],
                },
                {"frame": 2, "period": 1, "player_data": [{"player_id": 7, "joints": None}]},
            ]
        },
    )
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        pipeline.ingest_pose(con, 1925299, archive)
        report = audit_match(con, 1925299, archive)
        assert report["skeleton_rows"] == 2 and report["metric_rows"] == 1
        con.execute(
            """UPDATE pose_skeletons SET joints_json='{"neck":{"xyz":[1,2,3],"p90_mae_cm":9}}' WHERE pose_frame=1"""
        )
        with pytest.raises(ValueError, match="payload mismatch"):
            audit_match(con, 1925299, archive)


def test_duplicate_and_null_frame_uncertainty_stays_attached(tmp_path, monkeypatch):
    from pose2pitch.data.pose_playback import pose_window

    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    records = [
        {
            "frame": None,
            "timestamp": "00:00:01.00",
            "period": 1,
            "player_data": [
                {
                    "player_id": 7,
                    "joints": {
                        "neck": {"xyz": [1, 2, 3], "p90_mae_cm": error},
                        "midHip": {"xyz": [1, 2, 1], "p90_mae_cm": error},
                    },
                }
            ],
        }
        for error in [7, 21]
    ]
    archive = archive_at(tmp_path, {"poses.jsonl": records})
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        pipeline.ingest_pose(con, 1925299, archive)
        samples = pose_window(con, 1925299, 1000, 1000)
        assert len(samples) == 2
        assert [s["pose"]["avg_error_cm"] for s in samples] == [7, 21]
        assert all(s["pose"]["pose_confidence"] is not None for s in samples)


def test_source_audit_checks_metric_identity_and_exact_text(tmp_path, monkeypatch):
    from audit_pose_retention import audit_match

    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    archive = archive_at(
        tmp_path,
        {
            "poses.jsonl": [
                {"frame": 1, "period": 1, "player_data": [{"player_id": 7, "joints": {"neck": [1, 2, 3]}}]},
            ]
        },
    )
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        pipeline.ingest_pose(con, 1925299, archive)
        con.execute("UPDATE pose_metrics SET player_id=8")
        with pytest.raises(ValueError, match="unmatched"):
            audit_match(con, 1925299, archive)
        con.execute("UPDATE pose_metrics SET player_id=7")
        con.execute("UPDATE pose_source_frames SET raw_json=raw_json || ' '")
        with pytest.raises(ValueError, match="source mismatch"):
            audit_match(con, 1925299, archive)


def test_backfill_staging_lineage_is_verified_against_source(tmp_path, monkeypatch):
    from audit_pose_retention import audit_match
    from backfill_pose_lineage import backfill

    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    archive = archive_at(
        tmp_path,
        {
            "poses.jsonl": [
                {
                    "frame": 1,
                    "period": 1,
                    "player_data": [{"player_id": 7, "joints": None}, {"player_id": 8, "joints": {"neck": [1, 2, 3]}}],
                },
            ]
        },
    )
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        pipeline.ingest_pose(con, 1925299, archive)
        con.execute("UPDATE pose_skeletons SET source_observation=NULL")
        con.execute("UPDATE pose_metrics SET source_observation=NULL")
        backfill(con, 1925299)
        assert audit_match(con, 1925299, archive)["status"] == "passed"


@pytest.mark.parametrize("failure_point", ["copy", "success_log"])
def test_rebuild_rolls_back_late_failures(tmp_path, monkeypatch, failure_point):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    folder = tmp_path / "data" / "raw" / "1925299"
    folder.mkdir(parents=True)
    archive = folder / "1925299_bodypose.jsonl.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("poses.jsonl", '{"frame":1,"period":1,"player_data":[{"player_id":7,"joints":{"neck":[1,2,3]}}]}\n')
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        con.execute("INSERT INTO matches (match_id) VALUES (1925299)")
        pipeline.rebuild_pose(con, 1925299)
        tables = ["pose_skeletons", "pose_metrics", "pose_source_frames", "processing_runs"]
        original = {table: con.execute(f"SELECT * FROM {table}").fetchall() for table in tables}

        class FailingConnection:
            """Connection proxy that fails at the injected point and forwards everything else."""

            def execute(self, sql, *args):
                """Raise at the injected failure point, else run the statement on the real connection."""
                if failure_point == "copy" and sql.startswith("COPY pose_source_frames"):
                    raise RuntimeError("injected COPY failure")
                if failure_point == "success_log" and sql.startswith("INSERT INTO processing_runs"):
                    raise RuntimeError("injected log failure")
                return con.execute(sql, *args)

        with pytest.raises(RuntimeError, match="injected"):
            pipeline.rebuild_pose(FailingConnection(), 1925299)
        assert {table: con.execute(f"SELECT * FROM {table}").fetchall() for table in tables} == original


def test_blank_lines_and_crlf_source_text_are_preserved(tmp_path, monkeypatch):
    from audit_pose_retention import audit_match

    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    archive = tmp_path / "crlf.zip"
    source = '\r\n{"frame":1,"player_data":[{"player_id":7,"joints":{"neck":[1,2,3]}}]}\r\n\n'
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("poses.jsonl", source)
    with duckdb.connect(":memory:") as con:
        pipeline.init_schema(con)
        pipeline.ingest_pose(con, 1925299, archive)
        stored = con.execute("SELECT source_line,raw_json FROM pose_source_frames").fetchone()
        assert stored == (2, source.splitlines(keepends=True)[1])
        assert audit_match(con, 1925299, archive)["status"] == "passed"


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e9999"])
def test_pose_ingestion_rejects_non_finite_json_numbers(tmp_path, number):
    archive = tmp_path / "non-finite.zip"
    with zipfile.ZipFile(archive, "w") as payload:
        payload.writestr(
            "frames.jsonl", '{"frame":1,"player_data":[{"joints":{"neck":{"p90_mae_cm":' + number + "}}}]}\n"
        )
    with pytest.raises(ValueError, match="Non-finite number in pose JSON"):
        list(pipeline.iter_pose_source(archive))
