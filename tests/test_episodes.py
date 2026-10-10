"""Match Studio episodes and Insights (episode_v1 / insights_v1, spec 32): pure functions and API."""

import csv
import json
import importlib
import math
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

from app import derived_store, episodes, insights  # noqa: E402
from app.reachability import MotionParams, PoseParams, pose_reach_boundaries  # noqa: E402

pipeline = importlib.import_module("process_data")
M = fx.MATCH_ID
FORBIDDEN = re.compile(
    r"\b(saw|sees|noticed|perceived|wrong|mistake|should have|should|missed|caused|because of|"
    r"good decision|bad decision|poor|failed to|correct)\b",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- pure functions


def test_window_rule_is_bounded_and_never_crosses_the_period():
    assert episodes.episode_window(10_000, 11_000, 0, 60_000) == (7_000, 14_500)  # min 3 s after + 1.5 s tail
    assert episodes.episode_window(10_000, 18_000, 0, 60_000) == (7_000, 19_500)  # event end + tail
    assert episodes.episode_window(10_000, 40_000, 0, 60_000) == (7_000, 22_000)  # capped at anchor + 12 s
    assert episodes.episode_window(1_000, None, 0, 60_000) == (0, 5_500)  # clipped to period start
    assert episodes.episode_window(59_000, 59_500, 0, 60_000) == (56_000, 60_000)  # clipped to period end


def test_pose_status_follows_case_rule_then_resolved_frames():
    assert episodes.pose_status(None, 0)["status"] == "case_eligible"
    assert episodes.pose_status("pose_uncertainty_above_threshold", 5) == {
        "status": "inspectable",
        "reason": "pose_uncertainty_above_threshold",
    }
    assert episodes.pose_status("no_pose_observation_within_offset", 0)["status"] == "unavailable"


def test_pose_join_uses_explicit_tolerance_and_never_holds():
    obs = [{"timestamp_ms": 960}, {"timestamp_ms": 1000}, {"timestamp_ms": 1040}]
    assert episodes.nearest_observation(obs, 1000)["timestamp_ms"] == 1000
    assert episodes.nearest_observation(obs, 1100) is None  # 60 ms away: missing, not held
    assert episodes.nearest_observation([{"timestamp_ms": 980}, {"timestamp_ms": 1020}], 1000)["timestamp_ms"] == 980


def _track(n=6, x0=0.0, vx=3.0):
    """A straight-line focal track at 10 Hz."""
    return [
        {"t": 1000 + 100 * i, "x": x0 + vx * 0.1 * i, "y": 0.0, "vx": vx, "vy": 0.0, "speed": abs(vx), "detected": True}
        for i in range(n)
    ]


def _obs(t, facing, status="resolved"):
    """A pose-feature observation with the given facing and status."""
    return {
        "timestamp_ms": t,
        "facing_status": status,
        "torso_facing_deg": facing,
        "body_axis_deg": facing,
        "head_direction_deg": facing,
        "orientation_confidence": 90.0,
        "worst_core_error_cm": 8.0,
    }


def test_focal_series_only_conditions_on_resolved_measured_facing():
    track = _track()
    carrier = {r["t"]: {"x": r["x"] + 5.0, "y": 0.0} for r in track}
    goal = (-52.5, 0.0)
    pose = [_obs(1000, 0.0), _obs(1200, 180.0), _obs(1300, None, status="ambiguous")]
    series = episodes.focal_series(track, carrier, pose, goal, MotionParams())
    by_t = {f["t"]: f for f in series}
    assert by_t[1000]["reach_pose"] and by_t[1200]["reach_pose"]
    assert by_t[1100]["reach_pose"] is None and by_t[1100]["reach_pose_reason"] == "pose_missing"
    assert by_t[1300]["reach_pose"] is None and by_t[1300]["reach_pose_reason"] == "facing_unresolved"
    assert by_t[1300]["facing"]["torso_deg"] is None  # ambiguity never shown as a direction
    for f in series:
        radii = [d["radius_m"] for d in f["reach_xy"]]
        assert radii == sorted(radii)  # time-progressive regions grow
        assert f["t_xy_s"] is not None
        if f["drd_s"] is not None:
            assert f["drd_s"] >= 0 and math.isclose(f["t_pose_s"] - f["t_xy_s"], f["drd_s"], abs_tol=2e-3)
        else:
            assert f["t_pose_s"] is None  # no silent XY fallback
    # The cover point lies ahead (+x, between defender and carrier): facing +x costs nothing, facing -x costs turn time.
    assert by_t[1000]["drd_s"] == 0 and by_t[1200]["drd_s"] > 0
    assert len(by_t[1000]["reach_pose"]["boundary"]) == 36


def test_batched_boundaries_equal_separate_evaluation():
    states = [(0.0, 0.0, 2.0, 1.0, 30.0), (10.0, -5.0, -1.0, 0.0, 200.0)]
    together = pose_reach_boundaries(states, 1.0, MotionParams(), PoseParams())
    apart = [pose_reach_boundaries([s], 1.0, MotionParams(), PoseParams())[0] for s in states]
    assert together == apart


def test_summary_without_pose_is_explicit():
    series = episodes.focal_series(_track(), {}, [], None, MotionParams())
    summary = episodes.summarize(series, 1200)
    assert summary["anchor"]["t"] == 1200
    assert summary["n_resolved_facing"] == 0 and summary["drd_mean_s"] is None and summary["drd_peak"] is None
    assert all(f["cover_point"] is None for f in series)  # no carrier: no cover point


def test_ball_holder_prefers_event_intervals_then_tracking():
    events = [{"event_type": "player_possession", "player_id": 7, "t": 1000, "end_t": 2000}]
    assert episodes.ball_holder(events, 1500, 9) == (7, "dynamic_events_possession")
    assert episodes.ball_holder(events, 2500, 9) == (9, "tracking_possession")
    assert episodes.ball_holder(events, 2500, None) == (None, None)


def test_next_action_is_observed_outcome():
    events = [
        {
            "event_type": "player_possession",
            "event_id": "a",
            "player_id": 9,
            "t": 900,
            "end_t": 4000,
            "end_type": "shot",
            "pass_outcome": None,
            "targeted_id": None,
        },
        {
            "event_type": "player_possession",
            "event_id": "b",
            "player_id": 3,
            "t": 5000,
            "end_t": 6000,
            "end_type": "pass",
            "pass_outcome": "successful",
            "targeted_id": 4,
        },
    ]
    out = episodes.next_action_text(events, 9, 1000, {9: "Carrier", 3: "Keeper"})
    assert out["carrier_possession"]["end_type"] == "shot"
    assert out["text"].startswith("Carrier's possession ends in a shot") and "Keeper" in out["text"]
    assert episodes.next_action_text([], 9, 1000, {})["text"] is None


def test_distinct_attacks_keeps_one_episode_per_attack():
    items = [
        {"episode_id": str(i), "period": p, "anchor_clock_ms": t}
        for i, (p, t) in enumerate([(1, 0), (1, 20_000), (1, 70_000), (2, 71_000), (2, 90_000)])
    ]
    assert [e["episode_id"] for e in insights.distinct_attacks(items)] == ["0", "2", "3"]


def _listed(statuses):
    """Episode-list items with the given pose statuses, one second apart."""
    return [
        {"episode_id": f"9_{i}", "anchor_clock_ms": 1_000 * i, "pose": {"status": s}} for i, s in enumerate(statuses)
    ]


def test_pose_episodes_use_the_reports_representative_draw_when_cases_are_eligible():
    """insight_rule_v2: the same seeded case_rule_v1 draw as reports.select_case_studies, ordered by clock."""
    import random

    from app.reports import CaseRule, representative_sample

    statuses = ["case_eligible" if i % 3 else "inspectable" for i in range(40)] + ["unavailable"] * 5
    items = _listed(statuses)
    eligible = [e for e in items if e["pose"]["status"] == "case_eligible"]
    expected = random.Random(CaseRule().seed).sample(eligible, CaseRule().n_representative)
    chosen = insights.pose_episodes(items)
    assert [e["episode_id"] for e in chosen] == [
        e["episode_id"] for e in sorted(expected, key=lambda e: e["anchor_clock_ms"])
    ]
    assert representative_sample(eligible) == expected
    assert all(e["pose"]["status"] == "case_eligible" for e in chosen) and len(chosen) == 3


def test_pose_episodes_fall_back_to_the_earliest_inspection_only_episodes():
    items = _listed(["unavailable", "inspectable", "unavailable"] + ["inspectable"] * 10)
    assert [e["episode_id"] for e in insights.pose_episodes(items)] == ["9_1", "9_3", "9_4"]
    assert insights.pose_episodes(_listed(["inspectable", "unavailable"])) == _listed(["inspectable"])
    assert insights.pose_episodes(_listed(["unavailable"] * 4)) == []
    two = _listed(["case_eligible", "case_eligible"])
    assert insights.pose_episodes(two) == two  # fewer eligible than n_representative: all


def _bundle(status="inspectable", with_pose=True):
    """A synthetic episode bundle for the narrative tests."""
    track = _track(n=30)
    carrier = {r["t"]: {"x": r["x"] + 5.0, "y": 1.0, "speed": 4.0} for r in track}
    pose = [_obs(r["t"], 0.0 if i % 2 else 90.0) for i, r in enumerate(track)] if with_pose else []
    focal = episodes.focal_series(track, carrier, pose, (-52.5, 0.0), MotionParams())
    actor = lambda pid, name, team: {"player_id": pid, "short_name": name, "team_short": team}  # noqa: E731
    events = [
        {
            "event_type": "player_possession",
            "event_id": "p1",
            "player_id": 9,
            "player_name": "Carrier",
            "t": 1000,
            "end_t": 3500,
            "end_type": "shot",
            "pass_outcome": None,
            "targeted_id": None,
        }
    ]
    bundle = {
        "actors": {"defender": actor(7, "Defender", "Blue"), "carrier": actor(9, "Carrier", "Red")},
        "anchor_timestamp_ms": 1500,
        "clock": "00:01.5",
        "period": 1,
        "subtype": "pressing",
        "context": {"phase_type": "quick_break", "carrier_speed_mps": 4.0, "distance_to_goal_m": 30.0},
        "pose": {
            "status": status,
            "reason": None if status == "case_eligible" else "pose_uncertainty_above_threshold",
            "worst_core_error_cm": 10.4,
        },
        "focal": focal,
        "carrier_track": [{"t": t, "speed_mps": 4.0} for t in carrier],
        "events": events,
        "options": [
            {
                "t": 1500,
                "status": "available",
                "holder_id": 9,
                "holder_name": "Carrier",
                "options": [{"feasible": True}, {"feasible": False}],
            }
        ],
        "summary": episodes.summarize(focal, 1500),
        "window": {"start_ms": 1000, "end_ms": 3900},
        "next_action": episodes.next_action_text(events, 9, 1500, {9: "Carrier"}),
    }
    bundle["key_moments"] = episodes.key_moments(bundle)
    return bundle


@pytest.mark.parametrize("status,with_pose", [("case_eligible", True), ("inspectable", True), ("unavailable", False)])
def test_narrative_is_claim_safe_labelled_and_states_research_status(status, with_pose):
    narrative = episodes.narrate(_bundle(status, with_pose))
    assert list(narrative) == ["observe", "understand", "compare", "explain", "evidence"]
    text = []
    for step in narrative.values():
        assert step["question"] and step["focus_t"] is not None
        for sentence in step["sentences"]:
            assert sentence["level"] in {"observed", "derived", "estimated", "model", "status", "context"}
            text.append(sentence["text"])
    joined = "\n".join(text)
    assert not FORBIDDEN.search(joined), FORBIDDEN.search(joined)
    assert "not evidence that pose improves prediction" in joined or status == "unavailable"
    if status == "inspectable":
        assert "Inspection only" in joined and "case_rule_v1" in joined
    if status == "unavailable":
        assert "cannot be compared" in joined and "What tracking still shows" in joined
    assert "ends in a shot" in joined  # observed next action


# --------------------------------------------------------------------------- store + API


def _add_engagement(folder: Path) -> None:
    """Append an official-format on_ball_engagement row (engager 101 on carrier 201, period 2)."""
    path = folder / f"{M}_dynamic_events.csv"
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    columns = list(rows[0]) + ["player_in_possession_id", "end_type", "lead_to_shot", "team_in_possession_phase_type"]
    x, y = fx.position(101, 82)
    rows.append(
        {
            "event_id": "9_1",
            "index": 900,
            "match_id": M,
            "frame_start": 82,
            "frame_end": 86,
            "time_start": "00:00.0",
            "period": 2,
            "attacking_side": "left_to_right",
            "event_type": "on_ball_engagement",
            "event_subtype": "pressing",
            "player_id": 101,
            "team_id": fx.HOME,
            "x_start": x,
            "y_start": y,
            "player_in_possession_id": 201,
            "end_type": "indirect_regain",
            "lead_to_shot": "False",
            "team_in_possession_phase_type": "build_up",
        }
    )
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, restval="")
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Processed fixture store with an engagement and materialized derived tables."""
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    raw = tmp_path / "data" / "raw" / str(M)
    fx.write_match(raw)
    _add_engagement(raw)
    fx.write_pose_sample(tmp_path / "data" / "raw" / "bodypose_sample")
    db = tmp_path / "store.duckdb"
    with duckdb.connect(str(db)) as con:
        pipeline.init_schema(con)
        pipeline.process_match(con, M, pose_source="sample")
        for table in derived_store.TABLES:
            derived_store.materialize(con, table, M)
    from app import config, services

    monkeypatch.setitem(config.SETTINGS, "database_path", str(db))
    monkeypatch.setitem(config.SETTINGS, "matches", [M])
    monkeypatch.setattr(episodes, "CACHE_DIR", tmp_path / "cache")
    services._CLOCK_CACHE.clear()
    episodes._BUNDLE_CACHE.clear()
    episodes._CANDIDATE_CACHE.clear()
    yield db
    services._CLOCK_CACHE.clear()
    episodes._BUNDLE_CACHE.clear()
    episodes._CANDIDATE_CACHE.clear()


def test_episode_endpoints_on_fixture(store, tmp_path):
    from app.server import app

    client = TestClient(app)
    listing = client.get(f"/api/matches/{M}/episodes").json()
    assert listing["status"] == "available" and listing["episode_list_version"] == "episode_list_v1"
    item = next(e for e in listing["episodes"] if e["episode_id"] == "9_1")
    assert item["carrier"]["player_id"] == 201 and item["defender"]["player_id"] == 101
    assert item["pose"]["status"] == "inspectable" and item["pose"]["reason"] == "too_far_from_carrier"
    assert sum(listing["funnel"].values()) == len(listing["episodes"])

    body = client.get(f"/api/matches/{M}/episodes/9_1").json()
    assert body["episode_version"] == "episode_v1" and body["period"] == 2
    ts = [f["t"] for f in body["frames"]]
    assert ts == sorted(ts) and body["window"]["start_ms"] <= body["anchor_timestamp_ms"] <= body["window"]["end_ms"]
    posed = [f for f in body["focal"] if f["facing"]["torso_deg"] is not None]
    assert posed and all(f["reach_pose"] for f in posed if f["reach_xy"])
    assert all(abs(f["facing"]["pose_offset_ms"]) <= 20 for f in posed)  # explicit 25 Hz -> 10 Hz join
    assert all(f["reach_pose"] is None for f in body["focal"] if f["facing"]["torso_deg"] is None)
    assert set(body["narrative"]) == {"observe", "understand", "compare", "explain", "evidence"}
    assert body["model"]["pose_experiment"]["status"] == "evidence_recorded"  # committed evidence run in the repo
    assert body["quality"]["pose_source"] == "sample"
    assert body["quality"]["case_rule"]["outcome"] == "too_far_from_carrier"
    assert body["players"]["101"]["team_id"] == fx.HOME
    assert list((tmp_path / "cache").rglob("*.json"))  # disk cache written
    episodes._BUNDLE_CACHE.clear()
    assert client.get(f"/api/matches/{M}/episodes/9_1").json() == body  # identical from disk

    pose = client.get(f"/api/matches/{M}/episodes/9_1/pose", params={"player_id": 101}).json()
    assert pose["samples"] and all(s["player_id"] == 101 for s in pose["samples"])
    missing = client.get(f"/api/matches/{M}/episodes/0_0")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "EPISODE_NOT_FOUND"
    assert (
        client.get(f"/api/matches/{M}/episodes/9_1/pose", params={"player_id": 999}).json()["error"]["code"]
        == "PLAYER_NOT_FOUND"
    )


def test_missing_derived_tables_make_episodes_unavailable(store):
    with duckdb.connect(str(store)) as con:
        derived_store.drop_match(con, M, ("event_window",))
    from app.server import app

    body = TestClient(app).get(f"/api/matches/{M}/episodes").json()
    assert body["status"] == "unavailable" and "event_window" in body["reason"]


def test_insights_are_ordered_labelled_and_link_to_episodes(store):
    from app.server import app

    body = TestClient(app).get("/api/insights").json()
    assert body["insights_version"] == "insights_v1" and body["rule"] == "insight_rule_v2"
    kinds = [c["kind"] for c in body["cards"]]
    assert kinds[0] == "research_question" and kinds[-1] == "data_quality"
    assert body["cards"][0]["status"] == "evidence_recorded"
    assert "S1 (direction change) not met" in body["cards"][0]["estimate"]
    for card in body["cards"]:
        assert card["headline"] and card["status"] and card["lineage"] and card["links"]
        for field in ("observed", "estimate", "why_it_matters", "uncertainty"):
            assert field in card
        assert not FORBIDDEN.search(" ".join(str(card.get(k) or "") for k in ("headline", "observed", "estimate")))
    pose_cards = [c for c in body["cards"] if c["kind"] == "pose_episode"]
    assert pose_cards and pose_cards[0]["links"][0]["href"] == f"#/studio/{M}/9_1"
    assert pose_cards[0]["status"] == "inspection_only" and pose_cards[0]["preview"]["players"]


def test_insights_without_store_still_report_experiments(monkeypatch, tmp_path):
    from app import config

    monkeypatch.setitem(config.SETTINGS, "database_path", str(tmp_path / "missing.duckdb"))
    from app.server import app

    body = TestClient(app).get("/api/insights").json()
    assert body["store_available"] is False
    assert body["cards"][0]["kind"] == "research_question"
    assert {"reach-xy", "pass-choice-xy"} <= {c["id"] for c in body["cards"]}


def test_pose_experiment_status_follows_committed_evidence_runs_only(tmp_path):
    from app import insights, reports
    from app.config import ROOT

    blocked = reports.pose_experiment_status(tmp_path)
    assert blocked["status"] == "pre_registered_blocked" and blocked["summary"] is None
    card = insights.research_question_card({}, [], tmp_path)
    assert card["status"] == "pre_registered_blocked" and card["uncertainty"].startswith("Not estimated")
    assert "pre-registered and blocked" in insights._pose_arm_note(tmp_path)

    recorded = insights.research_question_card({"1925299": "full", "1996435": "full"}, [], ROOT)
    assert recorded["status"] == "evidence_recorded" and recorded["git_commit"]
    assert "1925299" in recorded["uncertainty"] and "1996435" in recorded["uncertainty"]
    assert not FORBIDDEN.search(recorded["estimate"])

    # a smoke-only (not_evidence) record never unblocks the status
    folder = tmp_path / "experiments" / reports.POSE_ABLATION_EXPERIMENT
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps({"not_evidence": True}), encoding="utf-8")
    assert reports.pose_experiment_status(tmp_path)["status"] == "pre_registered_blocked"


def test_narrative_states_recorded_pose_verdict():
    bundle = _bundle("inspectable", True)
    bundle["model"] = {"pose_experiment": {"status": "evidence_recorded", "summary": "S1 not met"}}
    joined = "\n".join(s["text"] for step in episodes.narrate(bundle).values() for s in step["sentences"])
    assert "Pre-registered pose ablation: S1 not met." in joined
    assert "not evidence that pose improves prediction" in joined and "has not run" not in joined
