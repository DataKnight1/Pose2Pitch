"""Private archive format and offline portal regression checks."""

import gzip
import hashlib
import json
import struct
from pathlib import Path

import pytest

from pose2pitch.portal.documents import Archive


def test_indexed_records_and_atomic_output(tmp_path):
    out = tmp_path / "test.p2p"
    with Archive(out, 1925299, "private", "full") as archive:
        archive.add("test", {"series": [1, None, 2]})
        assert not out.exists()
        with pytest.raises(ValueError):
            archive.add("test", {})
    data = out.read_bytes()
    assert data[:8] == b"P2PFILE1" and data[-8:] == b"P2PINDEX"
    (size,) = struct.unpack("<I", data[-12:-8])
    index = json.loads(data[-12 - size : -12])
    offset, length, raw_size, digest = index["records"]["test"]
    blob = data[offset : offset + length]
    assert hashlib.sha256(blob).hexdigest() == digest
    raw = gzip.decompress(blob)
    assert len(raw) == raw_size
    assert json.loads(raw)["series"] == [1, None, 2]
    with pytest.raises(ValueError), Archive(out, 1925299, "private", "full") as archive:
        archive.add("bad", [float("nan")])
    assert out.read_bytes() == data


def test_public_simulation_geometry() -> None:
    """Every tracking frame keeps 22 players on the pitch, apart from each other, and the ball at the carrier."""
    import itertools
    import math

    from scripts.portal.portal_simulation import HALF_LENGTH, HALF_WIDTH, TRACK_EVERY, Simulation, Snapshot, simulate

    sim: Simulation = simulate()
    for period in (1, 2):
        frames: list[Snapshot] = [s for s in sim.snapshots[period] if s.step % TRACK_EVERY == 0]
        assert len(frames) == sim.steps[period] // TRACK_EVERY + 1
        for index, snap in enumerate(frames):
            points: list[tuple[float, float]] = [(state[0], state[1]) for state in snap.players]
            assert len(points) == 22
            assert all(abs(x) <= HALF_LENGTH + 1 and abs(y) <= HALF_WIDTH + 1 for x, y in points)
            if index % 10 == 0:
                assert min(math.dist(a, b) for a, b in itertools.combinations(points, 2)) >= 0.5
            x: float
            y: float
            z: float
            x, y, z = snap.ball
            assert 0 < z < 10 and abs(x) <= HALF_LENGTH + 2 and abs(y) <= HALF_WIDTH
            if snap.carrier is not None:
                order: int = next(i for i, body in enumerate(sim.bodies) if body.pid == snap.carrier)
                assert math.dist((x, y), points[order]) < 0.6


def test_public_simulation_is_seeded_and_deterministic() -> None:
    """Two runs from the committed calibration produce identical trajectories and events."""
    from scripts.portal.portal_simulation import Match, Params, Snapshot, load_calibration

    params: Params = Params.from_calibration(load_calibration())
    runs: list[tuple[Snapshot, list[tuple[str, float, int]], dict[int, int]]] = []
    for _ in range(2):
        match: Match = Match(params)
        match.run()
        runs.append((match.snapshots[2][-1], [(e.kind, e.start, e.pid) for e in match.events], match.score))
    assert runs[0] == runs[1]


def test_public_simulation_follows_the_calibration() -> None:
    """Speeds, pass completion, detection and the event mix stay close to the calibrated aggregates."""
    from scripts.portal.portal_simulation import JsonValue, load_calibration, node, scalar, summary

    calibration: dict[str, JsonValue] = load_calibration()
    result: dict[str, float] = summary()
    real_p90: float = scalar(calibration, "kinematics", "midfielder", "speed_mps", "p90")
    assert abs(result["outfield_speed_p90"] - real_p90) / real_p90 < 0.25
    assert result["outfield_speed_p99"] > scalar(calibration, "kinematics", "midfielder", "speed_mps", "p95")
    assert abs(result["pass_completion"] - scalar(calibration, "possessions", "pass_completion")) < 0.1
    assert 0.4 < result["tracking_detected_share"] < scalar(calibration, "tracking", "person_detected_share") + 0.15
    assert 0.05 < result["pose_present_share"] < scalar(calibration, "pose", "present_share")
    assert (result["goals_home"], result["goals_away"]) == (2, 1)
    assert result["n_on_ball_engagement"] >= 20 and result["n_off_ball_run"] >= 10 and result["n_shot"] >= 3
    assert result["n_pass"] >= 40 and result["n_passing_option"] >= result["n_pass"]
    assert set(node(calibration, "engagements", "subtype_shares")) >= {"pressing", "pressure", "counter_press"}


def test_public_simulation_writes_the_pipeline_formats(tmp_path: Path) -> None:
    """The raw tree has the SkillCorner files, detection flags, missing pose and low-confidence joints."""
    import csv
    import gzip
    import json

    from scripts.portal.portal_simulation import JOINT_NAMES, MATCH_ID, JsonValue, metadata, write

    write(tmp_path)
    raw: Path = tmp_path / "data" / "raw" / str(MATCH_ID)
    match: dict[str, JsonValue] = json.loads((raw / f"{MATCH_ID}_match.json").read_text(encoding="utf-8"))
    assert match == json.loads(json.dumps(metadata()))
    assert (match["home_team_score"], match["away_team_score"]) == (2, 1)
    with (raw / f"{MATCH_ID}_tracking_extrapolated.jsonl").open(encoding="utf-8") as fh:
        frames: list[dict[str, JsonValue]] = [json.loads(line) for line in fh]
    detected: list[bool] = [p["is_detected"] for f in frames for p in f["player_data"]]
    assert len(frames) == sum(p["end_frame"] - p["start_frame"] + 1 for p in match["match_periods"])
    assert any(detected) and not all(detected)
    assert any(f["image_corners_projection"]["x_top_left"] is None for f in frames)
    present: int = 0
    missing: int = 0
    shaky: int = 0
    with gzip.open(raw.parent / "bodypose_sample" / f"sample_{MATCH_ID}_simulation.jsonl.gz", "rt") as fh:
        for line in fh:
            for entry in json.loads(line)["player_data"]:
                if entry["joints"] is None:
                    missing += 1
                    assert entry["is_detected"] is False
                    continue
                present += 1
                assert tuple(entry["joints"]) == JOINT_NAMES
                shaky += any(j["p90_mae_cm"] > 15 for j in entry["joints"].values())
    assert present > 10_000 and missing > 100 and shaky > 100
    with (raw / f"{MATCH_ID}_dynamic_events.csv").open(encoding="utf-8") as fh:
        events: list[dict[str, str]] = list(csv.DictReader(fh))
    kinds: set[str] = {row["event_type"] for row in events}
    assert kinds == {"player_possession", "passing_option", "on_ball_engagement", "off_ball_run"}
    assert {row["end_type"] for row in events if row["event_type"] == "player_possession"} >= {"pass", "shot"}
    assert sum(row["lead_to_goal"] == "True" and row["end_type"] == "shot" for row in events) == 3
    with (raw / f"{MATCH_ID}_phases_of_play.csv").open(encoding="utf-8") as fh:
        phases: list[dict[str, str]] = list(csv.DictReader(fh))
    assert len(phases) >= 10 and {"create", "finish"} <= {row["team_in_possession_phase_type"] for row in phases}


def test_reject_private_archive_in_public_viewer(tmp_path):
    """The build must reject a private export even if its ID matches the demonstration."""
    from scripts.portal.build_portal import verify_simulation
    from scripts.portal.portal_simulation import MATCH_ID, metadata

    path = tmp_path / "private.p2p"
    with Archive(path, MATCH_ID, "private", "full") as archive:
        archive.add("meta", metadata())
    with pytest.raises(ValueError, match="Only the generated simulation"):
        verify_simulation(path.read_bytes(), metadata())


@pytest.mark.parametrize(
    ("key", "payload", "message"),
    [
        ("events", [{"match_id": 42}], "Unexpected match"),
        ("defensive-twin/research", {"folds": [{"player_id": 9}]}, "Only aggregate research"),
    ],
)
def test_public_build_checks_records_outside_playback(tmp_path, key, payload, message):
    """A demo label cannot make unrelated event or individual research records public."""
    from scripts.portal.build_portal import verify_simulation
    from scripts.portal.portal_simulation import MATCH_ID, metadata

    path = tmp_path / "demo.p2p"
    with Archive(path, MATCH_ID, "demo", "full") as archive:
        archive.add(key, payload)
        archive.add("meta", {})
        archive.add("window/0", {})
    with pytest.raises(ValueError, match=message):
        verify_simulation(path.read_bytes(), metadata())


def test_film_copy_publishes_only_the_film_files(tmp_path: Path) -> None:
    """The Pages build copies the film page, video and poster, and refuses anything else in film/."""
    from scripts.portal.build_portal import FILM_FILES, copy_film

    copy_film(tmp_path)
    assert {p.name for p in (tmp_path / "film").iterdir()} == set(FILM_FILES)
    (tmp_path / "film" / "stray.txt").write_text("x", encoding="utf-8")
    with pytest.raises(RuntimeError):
        copy_film(tmp_path)
