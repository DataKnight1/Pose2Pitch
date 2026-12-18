"""Processed match data routes and retirement of the raw-file readers."""

from fastapi.testclient import TestClient

from pose2pitch.api.server import app
from test_episodes import M, store  # noqa: F401


def test_event_index_filters_pages_and_resolves_the_second_period(store):  # noqa: F811
    client = TestClient(app)
    base = f"/api/matches/{M}"
    period = client.get(f"{base}/meta").json()["periods"][1]
    first = client.get(f"{base}/events", params={"period": 2, "limit": 1}).json()
    assert first["total"] > 1 and len(first["events"]) == 1
    second = client.get(f"{base}/events", params={"period": 2, "limit": 1, "offset": 1}).json()
    a, b = first["events"][0], second["events"][0]
    assert a["event_id"] != b["event_id"]
    assert a["period"] == b["period"] == 2
    assert a["clock_ms"] == a["timestamp_ms"] + period["clock_offset_ms"]
    assert a["raw"]["event_type"] == a["event_type"]
    filtered = client.get(f"{base}/events", params={"clock_ms": a["clock_ms"], "event_type": a["event_type"]}).json()
    assert filtered["window"]["period"] == 2
    assert a["event_id"] in {row["event_id"] for row in filtered["events"]}
    assert all(row["period"] == 2 and row["event_type"] == a["event_type"] for row in filtered["events"])
    assert client.get(f"{base}/events", params={"limit": 101}).status_code == 422
    assert client.get("/api/matches/999000/events").status_code == 404


def test_old_reader_files_and_html_are_unserved():
    client = TestClient(app)
    assert client.get(f"/api/matches/{M}/reader-files").status_code == 404
    assert client.get(f"/api/matches/{M}/reader-files/tracking").status_code == 404
    assert client.get("/readers/SkillCorner_Tracking_Viewer.html").status_code == 404
    assert client.get("/readers/Dynamic_Events_Explorer.html").status_code == 404
