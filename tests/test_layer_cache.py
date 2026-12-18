"""Whole-match layers are reused from disk only for the same store version and code (pose2pitch/api/live.py)."""

from pathlib import Path

import pytest

from pose2pitch.api import live as live_api


@pytest.fixture
def cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the layer cache at an empty temporary folder."""
    monkeypatch.setattr(live_api, "CACHE_DIR", tmp_path)
    return tmp_path


def _counting_builder(calls: list[int]) -> live_api.Callable[[], live_api.Document]:
    """A builder that records each call and returns a small document."""

    def build() -> live_api.Document:
        """Return a document numbered by the call."""
        calls.append(1)
        return {"version": "test_v1", "calls": len(calls)}

    return build


def test_a_document_is_built_once_and_then_read_from_disk(cache_dir: Path) -> None:
    calls: list[int] = []
    store: tuple[str, int] = ("store.duckdb", 1)
    first: live_api.Document = live_api.cached_document(store, "live-1", _counting_builder(calls))
    second: live_api.Document = live_api.cached_document(store, "live-1", _counting_builder(calls))
    assert first == second == {"version": "test_v1", "calls": 1}
    assert len(calls) == 1
    assert len(list(cache_dir.glob("live-1_*.json"))) == 1


def test_a_rebuilt_store_never_gets_the_old_document(cache_dir: Path) -> None:
    calls: list[int] = []
    live_api.cached_document(("store.duckdb", 1), "live-1", _counting_builder(calls))
    rebuilt: live_api.Document = live_api.cached_document(("store.duckdb", 2), "live-1", _counting_builder(calls))
    assert rebuilt["calls"] == 2


def test_an_unreadable_cache_file_is_rebuilt(cache_dir: Path) -> None:
    calls: list[int] = []
    store: tuple[str, int] = ("store.duckdb", 1)
    live_api.cache_path(store, "live-1").parent.mkdir(parents=True, exist_ok=True)
    live_api.cache_path(store, "live-1").write_text("{not json", encoding="utf-8")
    document: live_api.Document = live_api.cached_document(store, "live-1", _counting_builder(calls))
    assert document["calls"] == 1
    assert live_api.cached_document(store, "live-1", _counting_builder(calls))["calls"] == 1
