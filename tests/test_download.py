"""Verified acquisition (scripts/pipeline/download_data.py) against a fake network."""

import hashlib
import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
dl = importlib.import_module("download_data")


class FakeResponse:
    """Minimal stand-in for a `requests` response (context manager, status, chunked content)."""

    def __init__(self, body: bytes, status: int = 200):
        """Response with the given body and status code."""
        self.body, self.status_code = body, status
        self.text = body.decode("utf-8", "replace")

    def __enter__(self):
        """Return the response itself."""
        return self

    def __exit__(self, *exc):
        """Do not suppress exceptions."""
        return False

    def raise_for_status(self):
        """Raise `HTTPError` for a 4xx/5xx status."""
        if self.status_code >= 400:
            raise dl.requests.HTTPError(f"{self.status_code}")

    def iter_content(self, chunk_size=1):
        """Yield the body in 7-byte chunks (the chunk size is ignored on purpose)."""
        for i in range(0, len(self.body), 7):
            yield self.body[i : i + 7]


class FakeSession:
    """Minimal stand-in for a `requests.Session` that serves fixed routes and records calls."""

    def __init__(self, routes):
        """Session serving `routes` (URL to bytes)."""
        self.routes, self.calls = routes, []

    def get(self, url, **_):
        """Serve a known route; any other URL raises `ConnectionError` (no real network)."""
        self.calls.append(url)
        if url not in self.routes:
            raise dl.requests.ConnectionError(f"blocked: {url}")
        return FakeResponse(self.routes[url])


def sha(data: bytes) -> str:
    """Hex SHA-256 of bytes."""
    return hashlib.sha256(data).hexdigest()


def pointer(data: bytes) -> str:
    """Git-LFS pointer text for the given bytes."""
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
    assert (
        dl.ensure_file("https://x/f", dest, sha256=sha(good), size=len(good), timeout=1, session=session)
        == "downloaded"
    )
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
        dl.ensure_file(
            "https://x/f", tmp_path / "f", sha256=None, size=None, timeout=1, session=FakeSession({}), offline=True
        )


def test_download_match_verifies_tracking_and_pose_and_reports_blocked_hosts(tmp_path, monkeypatch):
    rev = "a" * 40
    monkeypatch.setitem(dl.CFG["downloads"], "github_revision", rev)
    plan = dl.source_plan(7, rev)
    tracking = b'{"frame": 0}\n'
    routes = {plan[r]["url"]: f"{r} bytes".encode() for r in ("match", "dynamic_events", "phases_of_play")}
    routes[plan["tracking"]["pointer_url"]] = pointer(tracking).encode()
    routes[plan["tracking"]["url"]] = tracking
    manifest = (
        '{"base_url": "https://hf/base", "hf_revision": "main", "matches": {"7": {"file": "raw/7.jsonl.zip"}},'
        f' "files": {{"raw/7.jsonl.zip": {{"size_bytes": 4, "sha256": "{sha(b"zipz")}"}}}}}}'
    )
    routes[
        f"https://raw.githubusercontent.com/{dl.CFG['downloads']['github_repo']}/{rev}/data/bodypose/MANIFEST.json"
    ] = manifest.encode()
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


def _pose_only_routes(rev, match_id, body):
    """Routes serving an upstream pose manifest and archive for one match."""
    manifest = (
        '{"base_url": "https://hf/base", "hf_revision": "main", '
        f'"matches": {{"{match_id}": {{"file": "raw/{match_id}.jsonl.zip"}}}}, '
        f'"files": {{"raw/{match_id}.jsonl.zip": {{"size_bytes": {len(body)}, "sha256": "{sha(body)}"}}}}}}'
    )
    return {
        f"https://raw.githubusercontent.com/{dl.CFG['downloads']['github_repo']}/{rev}"
        "/data/bodypose/MANIFEST.json": manifest.encode()
    }


def _pose_result(tmp_path, monkeypatch, match_id, body, pose_from, extra_routes=None):
    """Run the downloader for pose only, with an optional `--pose-from` copy, and return the result."""
    rev = "c" * 40
    monkeypatch.setitem(dl.CFG["downloads"], "github_revision", rev)
    monkeypatch.setattr(dl, "source_plan", lambda *_: {})  # pose only
    routes = {**_pose_only_routes(rev, match_id, body), **(extra_routes or {})}
    session = FakeSession(routes)
    return dl.download_match(match_id, session=session, raw_root=tmp_path, pose_from=pose_from), session


def test_supplied_local_copy_is_verified_against_the_official_manifest(tmp_path, monkeypatch):
    body = b"official pose archive bytes"
    copy = tmp_path / "elsewhere" / "1925299.jsonl.zip"
    copy.parent.mkdir()
    copy.write_bytes(body)
    result, session = _pose_result(tmp_path, monkeypatch, 9, body, str(copy))
    entry = result["files"]["bodypose"]
    assert entry["verified_against"] == "upstream_manifest" and entry["action"] == "copied"
    assert entry["transport"] == {"kind": "user_supplied_copy", "source_type": "local_file"}
    assert copy.name not in (tmp_path / "9" / "download_manifest.json").read_text()
    assert (tmp_path / "9" / "9_bodypose.jsonl.zip").read_bytes() == body
    assert not any(url.startswith("https://hf/") for url in session.calls)  # official host never needed


def test_supplied_copy_with_wrong_bytes_is_quarantined(tmp_path, monkeypatch):
    copy = tmp_path / "tampered.zip"
    copy.write_bytes(b"not the official archive")
    result, _ = _pose_result(tmp_path, monkeypatch, 10, b"official pose archive bytes", str(copy))
    assert "bodypose" not in result["files"] and "does not match" in result["errors"]["bodypose"]
    assert not (tmp_path / "10" / "10_bodypose.jsonl.zip").exists()
    assert list((tmp_path / "10").glob("10_bodypose.jsonl.zip.part.corrupt-*"))


def test_signed_url_credentials_never_reach_the_manifest_or_logs(tmp_path, monkeypatch, caplog):
    body = b"official pose archive bytes"
    signed = "https://demo:password@storage.example.com/bucket/1996435.jsonl.zip?signature=redacted-demo#private"
    result, _ = _pose_result(tmp_path, monkeypatch, 11, body, signed, {signed: body})
    entry = result["files"]["bodypose"]
    assert entry["action"] == "downloaded"
    assert entry["transport"] == {"kind": "user_supplied_copy", "source_type": "url"}
    written = (tmp_path / "11" / "download_manifest.json").read_text()
    for private in ("password", "storage.example.com", "1996435.jsonl.zip", "redacted-demo", "#private"):
        assert private not in written
        assert private not in caplog.text


def test_failed_signed_url_credentials_never_reach_the_manifest_or_logs(tmp_path, monkeypatch, caplog):
    signed = "https://storage.example.com/pose.zip?signature=private-demo"
    result, _ = _pose_result(tmp_path, monkeypatch, 12, b"official pose archive bytes", signed)
    assert result["errors"]["bodypose"] == "Source request failed (ConnectionError)"
    assert "private-demo" not in (tmp_path / "12" / "download_manifest.json").read_text()
    assert "private-demo" not in caplog.text


def test_windows_drive_paths_are_classified_as_local() -> None:
    assert dl.supplied_source_type("D:" + "/private/archive.zip") == "local_file"
    assert dl.supplied_source_type("D:" + "\\private\\archive.zip") == "local_file"


def test_pose_from_argument_is_validated(capsys):
    with pytest.raises(SystemExit):
        dl.main(["--pose-from", "not-a-mapping"], download=lambda *a, **k: {"files": {}, "errors": {}})
    assert "not-a-mapping" not in capsys.readouterr().err
