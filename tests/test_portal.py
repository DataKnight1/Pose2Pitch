"""Private archive format and offline portal regression checks."""

import gzip
import hashlib
import json
import struct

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


def test_public_simulation_geometry():
    """Both attacking sequences keep coherent possession and unique player locations."""
    import itertools
    import math

    from scripts.portal.portal_simulation import AWAY, HOME, ball, shape

    for attack in (HOME, AWAY):
        for tick in range(121):
            t = tick / 10
            points = shape(t, attack)
            assert len(points) == 22
            assert all(abs(x) <= 52.5 and abs(y) <= 34 for x, y in points.values())
            assert min(math.dist(a, b) for a, b in itertools.combinations(points.values(), 2)) >= 1
            carrier, x, y, z = ball(t, attack)
            assert 0 < z < 1 and abs(x) <= 52.5 and abs(y) <= 34
            if carrier is not None:
                assert math.dist((x, y), points[carrier]) < 0.5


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
