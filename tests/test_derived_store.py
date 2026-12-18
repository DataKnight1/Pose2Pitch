"""Versioned analytical storage: lineage, idempotence, conflicts, atomicity."""

import dataclasses
import importlib
import json
import sys
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import skillcorner_like as fx  # noqa: E402

from pose2pitch.data import derived_store as ds
from pose2pitch.space.kinematics import causal_velocity

pipeline = importlib.import_module("process_data")
validator = importlib.import_module("validate_data")
cli = importlib.import_module("materialize_features")
M = fx.MATCH_ID


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Processed fixture store with the official-format match and pose sample (no derived tables yet)."""
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    fx.write_match(tmp_path / "data" / "raw" / str(M))
    fx.write_pose_sample(tmp_path / "data" / "raw" / "bodypose_sample")
    db = tmp_path / "store.duckdb"
    with duckdb.connect(str(db)) as con:
        pipeline.init_schema(con)
        pipeline.process_match(con, M, pose_source="sample")
    from pose2pitch import config
    from pose2pitch.data import services

    monkeypatch.setitem(config.SETTINGS, "database_path", str(db))
    monkeypatch.setitem(config.SETTINGS, "matches", [M])
    services._CLOCK_CACHE.clear()
    yield db
    services._CLOCK_CACHE.clear()


def count(con, sql, params=None):
    """First column of the first row of a query."""
    return con.execute(sql, params or []).fetchone()[0]


def test_materialize_all_tables_with_lineage(store):
    with duckdb.connect(str(store)) as con:
        results = {t: ds.materialize(con, t, M) for t in ds.TABLES}
        assert {r["status"] for r in results.values()} == {"written"}
        entries = {e["table_name"]: e for e in ds.catalog(con)}
        assert set(entries) == set(ds.TABLES)
        for name, entry in entries.items():
            assert entry["row_count"] == count(con, f"SELECT COUNT(*) FROM {name} WHERE match_id=?", [M]) > 0
            assert len(entry["input_fingerprint"]) == 64 and entry["schema_version"] == ds.DERIVED_SCHEMA_VERSION
            assert entry["pipeline_version"] == ds.PIPELINE_VERSION and entry["generated_at_utc"].endswith("Z")
            roles = {s["role"] for s in json.loads(entry["input_sources_json"])}
            assert roles <= set(ds.TABLES[name].input_roles) and "tracking" in roles
        # every source pose observation has a row, including null-joint entries
        assert entries["pose_features_25hz"]["row_count"] == count(
            con, "SELECT COUNT(*) FROM pose_skeletons WHERE match_id=?", [M]
        )
        assert count(con, "SELECT COUNT(*) FROM pose_features_25hz WHERE NOT pose_present") > 0
        assert (
            count(
                con,
                """SELECT COUNT(*) FROM pose_features_25hz WHERE NOT pose_present
                             AND (body_axis_deg IS NOT NULL OR stance_width_m IS NOT NULL
                                 OR facing_status <> 'unavailable')""",
            )
            == 0
        )
        assert (
            count(
                con,
                (
                    "SELECT COUNT(*) FROM pose_features_25hz WHERE facing_status <> 'resolved' AND torso_facing_deg IS "
                    "NOT NULL"
                ),
            )
            == 0
        )
        assert entries["event_window"]["row_count"] == len(ds.load_event_windows(con, M, ds.match_clocks(con, M)))
        assert ds.integrity_problems(con) == []


def test_rematerialize_is_idempotent_and_input_changes_are_explicit(store):
    name = "player_kinematics_10hz"
    with duckdb.connect(str(store)) as con:
        first = ds.materialize(con, name, M)
        stamp = ds.catalog(con, name, M)[0]["generated_at_utc"]
        again = ds.materialize(con, name, M)
        assert again == {**first, "status": "up_to_date"}
        assert ds.catalog(con, name, M)[0]["generated_at_utc"] == stamp
        assert count(con, f"SELECT COUNT(*) FROM {name}") == first["rows"]
        forced = ds.materialize(con, name, M, force=True)
        assert forced["status"] == "replaced" and forced["fingerprint"] == first["fingerprint"]
        assert count(con, f"SELECT COUNT(*) FROM {name}") == first["rows"]
        con.execute("UPDATE source_files SET sha256 = repeat('0', 64) WHERE match_id = ? AND role = 'tracking'", [M])
        with pytest.raises(ds.VersionConflict, match="--replace"):
            ds.materialize(con, name, M)
        with pytest.raises(ds.VersionConflict):
            ds.materialize(con, name, M, force=True)  # force never overrides a conflict
        replaced = ds.materialize(con, name, M, replace=True)
        assert replaced["status"] == "replaced" and replaced["rows"] == first["rows"]
        assert replaced["fingerprint"] != first["fingerprint"]
        assert count(con, f"SELECT COUNT(*) FROM {name}") == first["rows"] and ds.integrity_problems(con) == []


def test_metric_versions_coexist(store):
    base = ds.TABLES["player_kinematics_10hz"]
    alt = dataclasses.replace(base, metric_version="kinematics_v1_w800", params={**base.params, "window_ms": 800})
    with duckdb.connect(str(store)) as con:
        a = ds.materialize(con, base.name, M)
        b = ds.materialize(con, base.name, M, specs={base.name: alt})
        assert a["rows"] == b["rows"] and a["fingerprint"] != b["fingerprint"]
        assert {e["metric_version"] for e in ds.catalog(con, base.name, M)} == {base.metric_version, alt.metric_version}
        nulls = dict(
            con.execute(f"SELECT metric_version, COUNT(*) - COUNT(vx_mps) FROM {base.name} GROUP BY 1").fetchall()
        )
        assert nulls[alt.metric_version] > nulls[base.metric_version]  # longer window -> more incomplete windows
        assert ds.materialize(con, base.name, M)["status"] == "up_to_date"  # the other version is untouched


def test_kinematics_equal_the_python_reference_and_stay_null_without_a_window(store):
    with duckdb.connect(str(store)) as con:
        ds.materialize(con, "player_kinematics_10hz", M)
        player, period = con.execute("""SELECT player_id, period FROM player_kinematics_10hz
                                        GROUP BY 1, 2 ORDER BY COUNT(*) DESC LIMIT 1""").fetchone()
        rows = con.execute(
            """SELECT timestamp_ms, x_m, y_m, vx_mps, vy_mps FROM player_kinematics_10hz
                              WHERE player_id=? AND period=? ORDER BY timestamp_ms""",
            [player, period],
        ).fetchall()
        samples = [(t, x, y) for t, x, y, _, _ in rows]
        checked = 0
        for t, _, _, vx, vy in rows:
            ref = causal_velocity(samples, t)
            if ref is None:
                assert vx is None and vy is None
            else:
                assert vx == pytest.approx(ref["vx"], abs=1e-9) and vy == pytest.approx(ref["vy"], abs=1e-9)
                checked += 1
        assert checked > 0 and rows[0][3] is None


def test_failed_write_rolls_back_and_keeps_the_previous_version(store, monkeypatch):
    with duckdb.connect(str(store)) as con:
        ds.materialize(con, "event_window", M)
        before = count(con, "SELECT COUNT(*) FROM event_window")
        con.execute(
            "UPDATE source_files SET sha256 = repeat('1', 64) WHERE match_id = ? AND role = 'dynamic_events'", [M]
        )

        def boom(*args, **kwargs):
            """Simulate a failed write."""
            raise RuntimeError("disk full")

        monkeypatch.setattr(ds, "insert_columns", boom)
        with pytest.raises(RuntimeError):
            ds.materialize(con, "event_window", M, replace=True)
        with pytest.raises(RuntimeError):
            ds.materialize(con, "pose_features_25hz", M)
        assert count(con, "SELECT COUNT(*) FROM event_window") == before
        assert [e["table_name"] for e in ds.catalog(con)] == ["event_window"]
        assert count(con, "SELECT COUNT(*) FROM pose_features_25hz") == 0 and ds.integrity_problems(con) == []


def test_reprocessing_a_match_drops_its_derived_rows(store):
    with duckdb.connect(str(store)) as con:
        for table in ds.TABLES:
            ds.materialize(con, table, M)
        pipeline.process_match(con, M, force=True, pose_source="sample")
        assert ds.catalog(con) == []
        assert all(count(con, f"SELECT COUNT(*) FROM {t}") == 0 for t in ds.TABLES)


def test_parquet_export_with_lineage_sidecar(store, tmp_path):
    out = tmp_path / "derived"
    with duckdb.connect(str(store)) as con:
        with pytest.raises(KeyError):
            ds.export_parquet(con, "event_window", M, out)
        ds.materialize(con, "event_window", M)
        path = ds.export_parquet(con, "event_window", M, out)
        entry = ds.catalog(con, "event_window", M)[0]
        assert path.parent.name == f"match_id={M}"
        assert path.parent.parent.name == "event_window__schema-derived_v1__metric-event_windows_v1"
        assert count(con, f"SELECT COUNT(*) FROM read_parquet('{path.as_posix()}')") == entry["row_count"]
        assert (
            json.loads((path.parent / "_lineage.json").read_text())["input_fingerprint"] == entry["input_fingerprint"]
        )


def test_cli_validator_and_provenance(store, monkeypatch, capsys):
    assert cli.main(["--database", str(store), "--match", str(M)]) == 0
    assert cli.main(["--database", str(store), "--match", str(M)]) == 0
    assert capsys.readouterr().out.count("[UP_TO_DATE]") == len(ds.TABLES)
    monkeypatch.setitem(validator.CFG, "matches", [M])
    assert validator.validate(store, allow_partial_pose=True).failures == []
    from pose2pitch.api.server import app

    derived = TestClient(app).get("/api/provenance").json()["derived_tables"]
    assert {d["table_name"] for d in derived} == set(ds.TABLES) and all(d["match_id"] == M for d in derived)
    with duckdb.connect(str(store)) as con:
        con.execute("DELETE FROM player_kinematics_10hz WHERE rowid IN (SELECT MIN(rowid) FROM player_kinematics_10hz)")
    failures = validator.validate(store, allow_partial_pose=True).failures
    assert any(f.startswith("derived: player_kinematics_10hz") for f in failures)
    assert cli.main(["--database", str(store), "--match", str(M)]) == 1  # integrity problem -> non-zero exit
