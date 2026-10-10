import hashlib
import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
dl = importlib.import_module("download_data")


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self.body, self.status_code = body, status
        self.text = body.decode("utf-8", "replace")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise dl.requests.HTTPError(f"{self.status_code}")

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self.body), 7):
            yield self.body[i:i + 7]


class FakeSession:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **_):
        self.calls.append(url)
        if url not in self.routes:
            raise dl.requests.ConnectionError(f"blocked: {url}")
        return FakeResponse(self.routes[url])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pointer(data: bytes) -> str:
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha(data)}\nsize {len(data)}\n"


def test_lfs_pointer_parsing():
    data = b"tracking"
    assert dl.parse_lfs_pointer(pointer(data)) == (sha(data), len(data))
    with pytest.raises(ValueError):
        dl.parse_lfs_pointer('{"frame": 1}')
    with pytest.raises(ValueError):
        dl.parse_lfs_pointer("version https://git-lfs.github.com/spec/v1\noid md5:abc\nsize 1\n")


def test_verified_local_file_is_reused_without_network(tmp_path):
    data = b'{"frame":1}\n'
    dest = tmp_path / "t.jsonl"
    dest.write_bytes(data)
    session = FakeSession({})
    assert dl.ensure_file("https://x/t", dest, sha256=sha(data), size=len(data), timeout=1, session=session) == "reused"
    assert session.calls == []


def test_corrupted_local_file_is_quarantined_and_replaced(tmp_path):
    good = b"official bytes"
    dest = tmp_path / "f.csv"
    dest.write_bytes(b"truncated")
    session = FakeSession({"https://x/f": good})
    assert dl.ensure_file("https://x/f", dest, sha256=sha(good), size=len(good), timeout=1, session=session) == "downloaded"
    assert dest.read_bytes() == good
    assert [p.name for p in tmp_path.glob("f.csv.corrupt-*")]  # kept, not silently deleted


def test_mismatching_download_never_replaces_target(tmp_path):
    dest = tmp_path / "pose.zip"
    session = FakeSession({"https://hf/pose.zip": b"tampered"})
    with pytest.raises(dl.VerificationError):
        dl.ensure_file("https://hf/pose.zip", dest, sha256=sha(b"official"), size=8, timeout=1, session=session)
    assert not dest.exists()


def test_offline_mode_refuses_to_download(tmp_path):
    with pytest.raises(dl.VerificationError, match="offline"):
        dl.ensure_file("https://x/f", tmp_path / "f", sha256=None, size=None, timeout=1,
                       session=FakeSession({}), offline=True)


def test_download_match_verifies_tracking_and_pose_and_reports_blocked_hosts(tmp_path, monkeypatch):
    rev = "a" * 40
    monkeypatch.setitem(dl.CFG["downloads"], "github_revision", rev)
    plan = dl.source_plan(7, rev)
    tracking = b'{"frame": 0}\n'
    routes = {plan[r]["url"]: f"{r} bytes".encode() for r in ("match", "dynamic_events", "phases_of_play")}
    routes[plan["tracking"]["pointer_url"]] = pointer(tracking).encode()
    routes[plan["tracking"]["url"]] = tracking
    manifest = ('{"base_url": "https://hf/base", "hf_revision": "main", "matches": {"7": {"file": "raw/7.jsonl.zip"}},'
                f' "files": {{"raw/7.jsonl.zip": {{"size_bytes": 4, "sha256": "{sha(b"zipz")}"}}}}}}')
    routes[f"https://raw.githubusercontent.com/{dl.CFG['downloads']['github_repo']}/{rev}/data/bodypose/MANIFEST.json"] = manifest.encode()
    session = FakeSession(routes)  # HF archive deliberately unreachable
    result = dl.download_match(7, session=session, raw_root=tmp_path)
    assert result["upstream_revision"] == rev
    assert result["files"]["tracking"]["verified_against"] == "lfs_oid"
    assert result["files"]["match"]["verified_against"] == "recorded_only"
    assert "bodypose" in result["errors"] and "bodypose" not in result["files"]
    assert (tmp_path / "7" / "download_manifest.json").is_file()
    # Second run reuses everything and does not touch the data hosts again.
    session.calls.clear()
    again = dl.download_match(7, session=session, raw_root=tmp_path, include_pose=False)
    assert {f["action"] for f in again["files"].values()} == {"reused"}


def test_lfs_pointer_served_as_tracking_is_rejected(tmp_path, monkeypatch):
    rev = "b" * 40
    monkeypatch.setitem(dl.CFG["downloads"], "github_revision", rev)
    plan = dl.source_plan(8, rev)
    fake_pointer = pointer(b"x").encode()
    routes = {plan[r]["url"]: b"ok" for r in ("match", "dynamic_events", "phases_of_play")}
    routes[plan["tracking"]["pointer_url"]] = pointer(fake_pointer).encode()
    routes[plan["tracking"]["url"]] = fake_pointer
    result = dl.download_match(8, session=FakeSession(routes), raw_root=tmp_path, include_pose=False)
    assert "Git-LFS pointer" in result["errors"]["tracking"]
