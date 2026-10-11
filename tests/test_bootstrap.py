"""The launcher's orchestrator: stage order, defaults and failure propagation."""

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

bootstrap = importlib.import_module("bootstrap")


def _stub(monkeypatch, calls, download_status=0, materialize_status=0):
    """Replace the three stages with recorders returning the given statuses."""
    monkeypatch.setattr(bootstrap, "download_main", lambda argv: calls.append(("download", argv)) or download_status)
    monkeypatch.setattr(bootstrap, "process_main", lambda argv: calls.append(("process", argv)))
    monkeypatch.setattr(
        bootstrap, "materialize_main", lambda argv: calls.append(("materialize", argv)) or materialize_status
    )


def test_without_stage_flags_all_stages_run_in_order(monkeypatch):
    calls = []
    _stub(monkeypatch, calls)
    assert bootstrap.main(["--matches", "1925299"]) == 0
    assert calls == [
        ("download", ["--matches", "1925299"]),
        ("process", ["--matches", "1925299"]),
        ("materialize", ["--match", "1925299"]),
    ]


def test_a_failed_download_stops_before_processing(monkeypatch):
    calls = []
    _stub(monkeypatch, calls, download_status=1)
    assert bootstrap.main([]) == 1
    assert [name for name, _ in calls] == ["download"]


def test_single_stages_and_force(monkeypatch):
    calls = []
    _stub(monkeypatch, calls, materialize_status=1)
    assert bootstrap.main(["--process", "--force", "--matches", "1"]) == 0
    assert calls == [("process", ["--matches", "1", "--force"])]
    assert bootstrap.main(["--materialize", "--matches", "1", "2"]) == 1
    assert calls[-1] == ("materialize", ["--match", "1", "--match", "2"])
