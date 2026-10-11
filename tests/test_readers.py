"""Read-only source access for the bundled readers: availability, path confinement and provenance."""

import asyncio
import hashlib
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app import readers


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Synchronous test client for the readers router on a temporary raw directory."""
    monkeypatch.setattr(readers, "RAW_ROOT", tmp_path)
    app = FastAPI()
    app.include_router(readers.router)

    class Client:
        """Minimal synchronous wrapper around an ASGI `httpx` client."""

        def request(self, method, path, **kwargs):
            """Send one request to the app and return the response."""

            async def send():
                """The asynchronous request."""
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as session:
                    return await session.request(method, path, **kwargs)

            return asyncio.run(send())

        def get(self, path):
            """GET request."""
            return self.request("GET", path)

        def post(self, path, **kwargs):
            """POST request."""
            return self.request("POST", path, **kwargs)

    yield Client(), tmp_path


def test_manifest_missing_and_readonly_source(client):
    client, root = client
    match = readers.SETTINGS["matches"][0]
    directory = root / str(match)
    directory.mkdir()
    source = directory / f"{match}_match.json"
    source.write_bytes(b'{"id": 123}')
    response = client.get(f"/api/matches/{match}/reader-files")
    assert response.status_code == 200
    manifest = response.json()
    assert manifest["lineage"] == "SOURCE"
    files = {f["kind"]: f for f in manifest["files"]}
    assert files["metadata"]["bytes"] == len(source.read_bytes())
    assert files["tracking"]["bytes"] is None
    assert not files["tracking"]["available"]
    assert client.get(files["metadata"]["url"]).content == source.read_bytes()
    assert client.get(files["tracking"]["url"]).status_code == 404
    assert client.post(files["metadata"]["url"], content=b"changed").status_code == 405
    assert source.read_bytes() == b'{"id": 123}'


def test_rejects_unconfigured_matches_and_paths(client):
    client, _ = client
    match = readers.SETTINGS["matches"][0]
    for path in [
        "999000/reader-files",
        "999000/reader-files/metadata",
        f"{match}/reader-files/bodypose",
        f"{match}/reader-files/settings.json",
        f"{match}/reader-files/%2E%2E%2Fdownload_manifest.json",
    ]:
        assert client.get(f"/api/matches/{path}").status_code == 404


# Git blob ids of the vendored readers in SkillCorner/opendata (viz_tools/ and the repository
# LICENSE) at the pinned revision 4340d274572876239c154c90bc507a9b3250a656, verified 2026-10-10.
UPSTREAM_READER_BLOBS = {
    "Dynamic_Events_Explorer.html": "f4a423e32554548c8dccf6b6795d443a243f0f6c",
    "SkillCorner_Tracking_Viewer.html": "b25ec78dad7b2826a4fc70620d3fcdaed02c07da",
    "LICENSE": "c1b414c6a4553572fec4a3e4c87ceddcdc73ffd9",
}


def test_vendored_readers_are_byte_identical_to_the_pinned_upstream_files():
    root = Path(__file__).resolve().parents[1] / "web" / "readers"
    for name, blob in UPSTREAM_READER_BLOBS.items():
        data = (root / name).read_bytes()
        assert hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == blob, name
