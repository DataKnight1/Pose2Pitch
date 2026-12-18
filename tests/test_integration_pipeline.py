"""Official-format fixture -> ingestion -> DuckDB -> validation -> API (no real data)."""

import importlib
import sys
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import skillcorner_like as fx  # noqa: E402

pipeline = importlib.import_module("process_data")
validator = importlib.import_module("validate_data")


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Processed fixture store with the official-format match and pose sample."""
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    fx.write_match(tmp_path / "data" / "raw" / str(fx.MATCH_ID))
    fx.write_pose_sample(tmp_path / "data" / "raw" / "bodypose_sample")
    db = tmp_path / "store.duckdb"
    with duckdb.connect(str(db)) as con:
        pipeline.init_schema(con)
        pipeline.process_match(con, fx.MATCH_ID, pose_source="sample")
        pipeline.create_indexes(con)
        # Regression: a forced rebuild with ART indexes present crashed DuckDB 1.3.2.
        pipeline.drop_indexes(con)
        pipeline.process_match(con, fx.MATCH_ID, force=True, pose_source="sample")
        pipeline.create_indexes(con)
    from pose2pitch import config
    from pose2pitch.data import services

    monkeypatch.setitem(config.SETTINGS, "database_path", str(db))
    monkeypatch.setitem(config.SETTINGS, "matches", [fx.MATCH_ID])
    services._CLOCK_CACHE.clear()
    yield db
    services._CLOCK_CACHE.clear()


@pytest.fixture()
def client(store):
    """API test client on the fixture store."""
    from pose2pitch.api.server import app

    return TestClient(app)


def test_store_contract_v2(store):
    with duckdb.connect(str(store), read_only=True) as con:
        q = lambda sql: con.execute(sql).fetchall()  # noqa: E731
        assert q("SELECT COUNT(*) FROM tracking_ball WHERE period IS NULL AND timestamp_ms IS NOT NULL") == [(0,)]
        assert q("SELECT COUNT(*) FROM tracking_ball WHERE period IS NULL") == [(19,)]
        assert q("SELECT COUNT(*) FROM dynamic_events WHERE period IS NULL") == [(0,)]
        assert q("SELECT COUNT(*) FROM dynamic_events WHERE event_type='passing_option' AND epv_total IS NOT NULL") == [
            (0,)
        ]
        assert q("SELECT role, verified_against FROM source_files WHERE role='bodypose_sample'")[0][1] is None
        assert q("SELECT COUNT(*) FROM pose_metrics") == [(26,)]  # only entries with joints
        assert q("SELECT COUNT(*) FROM pose_skeletons") == [(52,)]  # null-joint entries retained


def test_validation_is_strict_about_partial_pose(store, monkeypatch):
    monkeypatch.setitem(validator.CFG, "matches", [fx.MATCH_ID])
    assert any("pose status 'sample'" in f for f in validator.validate(store).failures)
    assert validator.validate(store, allow_partial_pose=True).failures == []


def test_meta_exposes_disjoint_period_clocks(client):
    meta = client.get(f"/api/matches/{fx.MATCH_ID}/meta").json()
    p1, p2 = meta["periods"]
    assert p1["end_timestamp_ms"] == 5000 and p2["start_timestamp_ms"] == 3000
    assert p2["clock_start_ms"] > p1["clock_end_ms"]
    assert p1["home_attacking_side"] == "right_to_left" and p2["home_attacking_side"] == "left_to_right"
    assert meta["pose_source"]["status"] == "sample"
    assert meta["first_pose_period"] == 2


def test_overlap_window_never_merges_periods(client):
    seg = client.get(f"/api/matches/{fx.MATCH_ID}/segment?start_ms=3500&duration_ms=1000&include_pose=true").json()
    keys = [(f["period"], f["timestamp_ms"]) for f in seg["frames"]]
    assert len(keys) == len(set(keys)) == 22
    assert {p for p, _ in keys} == {1, 2}
    assert max(len(f["players"]) for f in seg["frames"]) == 4
    clocks = [f["clock_ms"] for f in seg["frames"]]
    assert clocks == sorted(clocks) and len(set(clocks)) == len(clocks)
    p2_offset = client.get(f"/api/matches/{fx.MATCH_ID}/meta").json()["periods"][1]["clock_offset_ms"]
    playback = client.get(
        f"/api/matches/{fx.MATCH_ID}/segment?start_ms={3500 + p2_offset}&duration_ms=1000&timebase=playback"
    ).json()
    assert {f["period"] for f in playback["frames"]} == {2}


def test_snapshot_uses_period_specific_goal_and_resolved_facing(client):
    first = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/snapshot?timestamp_ms=1000&period=1").json()
    assert first["context"]["attacking_side"] == "right_to_left"
    assert first["context"]["own_goal_xy"] == [52.5, 0.0]
    second = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/snapshot?timestamp_ms=4000&period=2").json()
    assert second["context"]["own_goal_xy"] == [-52.5, 0.0]
    assert second["facing"]["status"] == "resolved"
    assert abs(((second["facing"]["facing_deg"] + 180) % 360) - 180) < 1e-6
    assert second["drs"]["version"] == "drs_v0_3"
    ambiguous = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/snapshot?timestamp_ms=4000").json()
    assert ambiguous["period_resolution"] == "ambiguous_earliest" and ambiguous["period"] == 1


def test_event_context_is_period_filtered_and_unmirrored(client):
    ctx = client.get(f"/api/matches/{fx.MATCH_ID}/context?timestamp_ms=4000&period=2").json()
    assert ctx["period"] == 2 and all(e["period"] == 2 for e in ctx["events"])
    possession = next(e for e in ctx["events"] if e["event_type"] == "player_possession" and e["player_id"] == 201)
    x, y = fx.position(201, possession["frame"])
    assert possession["x_start_pitch"] == pytest.approx(x) and possession["y_start_pitch"] == pytest.approx(y)
    option = next(e for e in ctx["events"] if e["event_type"] == "passing_option")
    assert option["epv_total"] is None and option["pressure"] is None
    first = client.get(f"/api/matches/{fx.MATCH_ID}/context?timestamp_ms=4000&period=1").json()
    assert first["phases"] and first["phases"][0]["crosses_period_boundary"] is True


def test_errors_follow_the_contract(client):
    assert client.get("/api/matches/1/meta").json()["error"]["code"] == "MATCH_NOT_PROCESSED"
    assert (
        client.get(f"/api/matches/{fx.MATCH_ID}/players/999/snapshot?timestamp_ms=0").json()["error"]["code"]
        == "PLAYER_NOT_FOUND"
    )
    bad = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/snapshot?timestamp_ms=0&period=4")
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_TIME_WINDOW"


def test_invalid_parameters_name_the_problem_without_echoing_input(client):
    schema = client.get("/openapi.json").json()
    segment = schema["paths"]["/api/matches/{match_id}/segment"]["get"]
    response_schema = segment["responses"]["422"]["content"]["application/json"]["schema"]
    assert response_schema["$ref"] == "#/components/schemas/ErrorEnvelope"
    cases = [
        ("segment?duration_ms=999", "duration_ms", "INVALID_TIME_WINDOW"),
        ("context?period=2", "timestamp_ms", "INVALID_TIME_WINDOW"),
        ("events?limit=invalid-input", "limit", "INVALID_PARAMETER"),
    ]
    for path, field, code in cases:
        response = client.get(f"/api/matches/{fx.MATCH_ID}/{path}")
        assert response.status_code == 422 and "invalid-input" not in response.text
        body = response.json()
        assert body["error"]["code"] == code
        assert field in body["detail"] == body["error"]["message"]
        assert body["error"]["details"]["fields"] == [field]


def test_store_missing_omits_local_path(client, monkeypatch, tmp_path):
    from pose2pitch.config import SETTINGS

    monkeypatch.setitem(SETTINGS, "database_path", str(tmp_path / "private-folder" / "absent.duckdb"))
    response = client.get("/api/matches")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MATCH_NOT_PROCESSED"
    assert "private-folder" not in response.text


def test_gzip_segment_preserves_clocks_nulls_and_joints(client):
    from pose2pitch.data.services import tracking_segment

    url = f"/api/matches/{fx.MATCH_ID}/segment?start_ms=3500&duration_ms=1000&include_pose=true"
    expected = tracking_segment(fx.MATCH_ID, 3500, 1000, include_pose=True)
    for mode, compress in (("identity", False), ("br, gzip;q=0", False), ("br, GZip;q=0.8", True)):
        response = client.get(url, headers={"Accept-Encoding": mode})
        assert response.status_code == 200 and response.json() == expected
        assert response.headers["vary"] == "Accept-Encoding"
        if compress:
            assert response.headers["content-encoding"] == "gzip"
            assert int(response.headers["content-length"]) < len(response.content)
        else:
            assert "content-encoding" not in response.headers


def test_analytics_endpoints_on_fixture(client):
    q = "timestamp_ms=4000&period=2"  # pose for player 101 exists in period 2 around 4.0 s
    reach = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/reachability?{q}&horizon_ms=1000").json()
    assert reach["lineage"] == "EXPERIMENTAL" and reach["xy"]["status"] == "available"
    assert reach["facing"]["status"] == "resolved" and reach["pose"]["status"] == "available"
    assert len(reach["pose"]["boundary"]) == 36 and reach["calibrated_horizon"] is True
    no_pose = client.get(f"/api/matches/{fx.MATCH_ID}/players/102/reachability?{q}").json()
    assert no_pose["pose"]["status"] == "unavailable" and no_pose["pose"]["reason"] == "pose_missing"
    vision = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/vision?{q}").json()
    assert vision["status"] == "available" and 0 <= min(t["p_visible"] for t in vision["targets"]) <= 1
    assert len(vision["grid"]["p_visible"]) == len(vision["grid"]["x"]) * len(vision["grid"]["y"])
    blind = client.get(f"/api/matches/{fx.MATCH_ID}/players/201/vision?{q}").json()
    assert blind["status"] == "unavailable" and blind["reason"] == "pose_missing"
    options = client.get(f"/api/matches/{fx.MATCH_ID}/players/101/options?{q}").json()
    assert options["status"] == "available" and {o["receiver_id"] for o in options["options"]} == {102}
    assert options["awareness"]["status"] == "available"
    space = client.get(f"/api/matches/{fx.MATCH_ID}/space?{q}").json()
    assert space["status"] == "available" and space["attacking_side"] == "away"
    assert len(space["grid"]["owner"]) == len(space["grid"]["x"]) * len(space["grid"]["y"])
    missing = client.get(f"/api/matches/{fx.MATCH_ID}/players/999/vision?{q}")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "PLAYER_NOT_FOUND"
    prov = client.get("/api/provenance").json()
    assert prov["versions"]["facing"] == "facing_v2" and prov["pose_status"] == {str(fx.MATCH_ID): "sample"}


def test_an_outdated_or_differently_sourced_match_is_rebuilt_without_force(store, monkeypatch):
    with duckdb.connect(str(store)) as con:
        assert pipeline.stale_reason(con, fx.MATCH_ID, "bodypose_sample") is None
        assert "pose source 'bodypose_sample'" in pipeline.stale_reason(con, fx.MATCH_ID, "bodypose")
        runs = lambda: con.execute(  # noqa: E731
            "SELECT COUNT(*) FROM processing_runs WHERE match_id = ?", [fx.MATCH_ID]
        ).fetchone()[0]
        before = runs()
        pipeline.process_match(con, fx.MATCH_ID, pose_source="sample")  # current: skipped
        assert runs() == before
        # A store from an older pipeline has the match but no source lineage.
        con.execute("DELETE FROM source_files WHERE match_id = ?", [fx.MATCH_ID])
        assert "older pipeline" in pipeline.stale_reason(con, fx.MATCH_ID, "bodypose_sample")
        pipeline.process_match(con, fx.MATCH_ID, pose_source="sample")  # stale: rebuilt
        assert runs() == before + 1
        assert pipeline.stale_reason(con, fx.MATCH_ID, "bodypose_sample") is None
        # A match without an official sample stores no pose. Asking for the sample then changes
        # nothing, so it must not rebuild the match on every run.
        for sample in (store.parent / "data" / "raw" / "bodypose_sample").glob("*"):
            sample.unlink()
        pipeline.process_match(con, fx.MATCH_ID, pose_source="none")  # pose source changed: rebuilt
        assert runs() == before + 2
        pipeline.process_match(con, fx.MATCH_ID, pose_source="sample")  # no sample exists: skipped
        assert runs() == before + 2
