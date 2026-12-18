"""Post-match reports and case-study rule: claim policy, funnel, determinism."""

import importlib
import json
import re
import sys
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import skillcorner_like as fx  # noqa: E402

from pose2pitch.data import derived_store
from pose2pitch.match import reports
from pose2pitch.space.reachability import MotionParams

pipeline = importlib.import_module("process_data")
builder = importlib.import_module("build_reports")
M = fx.MATCH_ID
FORBIDDEN = re.compile(r"\b(saw|sees|noticed|perceived|wrong|mistake|should have|caused|because of)\b", re.IGNORECASE)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Processed fixture store with materialized derived tables."""
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    fx.write_match(tmp_path / "data" / "raw" / str(M))
    fx.write_pose_sample(tmp_path / "data" / "raw" / "bodypose_sample")
    db = tmp_path / "store.duckdb"
    with duckdb.connect(str(db)) as con:
        pipeline.init_schema(con)
        pipeline.process_match(con, M, pose_source="sample")
        for table in derived_store.TABLES:
            derived_store.materialize(con, table, M)
    from pose2pitch import config
    from pose2pitch.data import services

    monkeypatch.setitem(config.SETTINGS, "database_path", str(db))
    monkeypatch.setitem(config.SETTINGS, "matches", [M])
    services._CLOCK_CACHE.clear()
    yield db
    services._CLOCK_CACHE.clear()


def eligible_row(**overrides):
    """A case-candidate row that meets case_rule_v1, overridden by keyword arguments."""
    row = {
        "event_id": "1_0",
        "period": 1,
        "anchor_timestamp_ms": 1000,
        "anchor_clock_ms": 1000,
        "engager_id": 7,
        "team_id": 1,
        "event_subtype": "pressing",
        "attacking_side": "left_to_right",
        "carrier_id": 9,
        "e_x": 0.0,
        "e_y": 0.0,
        "e_vx": 0.0,
        "e_vy": 0.0,
        "e_detected": True,
        "c_x": 4.0,
        "c_y": 0.0,
        "c_detected": True,
        "pose_timestamp_ms": 1000,
        "pose_present": True,
        "facing_status": "resolved",
        "torso_facing_deg": 180.0,
        "orientation_confidence": 95.0,
        "worst_core_error_cm": 6.0,
        "head_torso_delta_deg": 0.0,
    }
    row.update(overrides)
    return row


def test_exclusion_reasons_follow_the_documented_order():
    rule = reports.CaseRule()
    assert reports.exclusion_reason(eligible_row(), rule) is None
    cases = {
        "carrier_unknown": {"carrier_id": None},
        "not_in_tracking_at_anchor": {"c_x": None},
        "not_detected_at_anchor": {"e_detected": False},
        "too_far_from_carrier": {"c_x": 30.0},
        "no_pose_observation_within_offset": {"pose_timestamp_ms": None},
        "pose_observation_empty": {"pose_present": False},
        "facing_not_resolved": {"facing_status": "ambiguous", "torso_facing_deg": None},
        "facing_confidence_below_threshold": {"orientation_confidence": 70.0},
        "pose_uncertainty_above_threshold": {"worst_core_error_cm": 12.0},
        "no_complete_velocity_window": {"e_vx": None},
    }
    for reason, change in cases.items():
        assert reports.exclusion_reason(eligible_row(**change), rule) == reason
    # earlier conditions win: an undetected player without pose is reported as undetected
    assert (
        reports.exclusion_reason(eligible_row(e_detected=False, pose_timestamp_ms=None), rule)
        == "not_detected_at_anchor"
    )


def test_case_description_separates_observed_estimated_and_model_values():
    case = reports.describe_case(eligible_row(), {7: "Defender A", 9: "Carrier B"}, 105.0, MotionParams(0.2, 7.0, 8.0))
    assert case["observed"]["distance_m"] == 4.0
    assert case["estimated"]["facing_offset_to_carrier_deg"] == 180.0  # facing directly away from the carrier
    assert case["model"]["recovery_debt_s"] > 0  # facing away from the cover point costs time
    assert "Defender A" in case["text"] and "uncalibrated" in case["text"] and not FORBIDDEN.search(case["text"])
    toward = reports.describe_case(eligible_row(torso_facing_deg=0.0), {}, 105.0, MotionParams(0.2, 7.0, 8.0))
    assert toward["estimated"]["facing_offset_to_carrier_deg"] == 0.0


def test_report_on_fixture_is_honest_and_deterministic(store):
    with duckdb.connect(str(store), read_only=True) as con:
        a = reports.match_report(con, M, {"research": {}}, ROOT)
        b = reports.match_report(con, M, {"research": {}}, ROOT)
    for key in ("coverage", "claims", "case_studies", "results"):
        assert a[key] == b[key]
    assert a["lineage"]["pose_status"] == "sample"
    assert set(a["lineage"]["derived_tables"]) == set(derived_store.TABLES)
    cases = a["case_studies"]
    assert cases["n_candidates"] == sum(cases["funnel"].values())  # nothing selected silently
    assert cases["status"] in ("available", "no_eligible_case")
    assert {c["level"] for c in a["claims"]} == {"descriptive"}
    assert any("not representative" in c["text"] for c in a["claims"])  # sample pose is labelled as such
    assert {r["level"] for r in a["results"]} <= {"comparative_predictive", "none"}
    for r in a["results"]:  # every comparative claim carries its required context (docs/research.md)
        if r["level"] == "comparative_predictive":
            assert {"n", "split", "baseline", "uncertainty", "git_commit"} <= set(r["context"])
    assert any("pose_reachability_ablation" in r["experiment_id"] for r in a["results"])
    text = reports.render_markdown(a)
    assert "## Limitations" in text and "## Not claimed" in text and "EXPERIMENTAL" in text
    analytical = [line for line in text.split("## Not claimed")[0].splitlines() if not line.startswith("> ")]
    assert not FORBIDDEN.search("\n".join(analytical))  # disclaimers and the not-claimed list excluded


def test_missing_derived_tables_are_reported_not_filled(store):
    with duckdb.connect(str(store)) as con:
        derived_store.drop_match(con, M, ("pose_features_25hz",))
        report = reports.match_report(con, M, {"research": {}}, ROOT)
    assert report["case_studies"]["status"] == "unavailable"
    assert "pose_features_25hz" in report["case_studies"]["reason"]
    assert report["coverage"]["pose"]["observations"] == 0


def test_cli_and_endpoint(store, tmp_path, monkeypatch):
    monkeypatch.setitem(builder.CFG, "matches", [M])
    out = tmp_path / "reports"
    assert builder.main(["--database", str(store), "--out", str(out)]) == 0
    saved = json.loads((out / str(M) / "post_match_report.json").read_text())
    assert saved["report_version"] == reports.REPORT_VERSION
    assert (out / str(M) / "post_match_report.md").read_text().startswith("# Post-match report:")
    assert builder.main(["--database", str(store), "--out", str(out), "--match", "42"]) == 1
    from pose2pitch.api.server import app

    client = TestClient(app)
    body = client.get(f"/api/matches/{M}/report").json()
    assert body["report_version"] == reports.REPORT_VERSION and body["match"]["match_id"] == M
    assert client.get("/api/matches/42/report").status_code == 404


def test_batch_build_records_one_code_state(store, tmp_path, monkeypatch):
    """Writing the first report must not make the second report record a dirty worktree."""
    calls = []
    monkeypatch.setattr(
        "pose2pitch.research.experiment.git_state",
        lambda root=None: calls.append(1) or {"git_commit": "abc", "dirty_worktree": False},
    )
    monkeypatch.setitem(builder.CFG, "matches", [M, M])
    assert builder.main(["--database", str(store), "--out", str(tmp_path / "r")]) == 0
    assert len(calls) == 1
    saved = json.loads((tmp_path / "r" / str(M) / "post_match_report.json").read_text())
    assert saved["lineage"]["code"] == {"git_commit": "abc", "dirty_worktree": False}
