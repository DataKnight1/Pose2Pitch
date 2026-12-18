"""API regression checks for private local metadata."""

from fastapi.testclient import TestClient

from pose2pitch.api import server


def test_missing_store_does_not_disclose_a_local_path(monkeypatch) -> None:
    """The existing 503 envelope does not include exception details or local paths."""

    def missing_store(_match_id: int) -> None:
        """Simulate a missing local database without opening one."""
        raise FileNotFoundError("Store not found at /private-workstation/store.duckdb")

    monkeypatch.setattr(server, "match_meta", missing_store)
    response = TestClient(server.app).get("/api/matches/1/meta")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MATCH_NOT_PROCESSED"
    assert "private-workstation" not in response.text
    assert "store.duckdb" not in response.text
