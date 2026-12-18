"""Published experiment results: aggregate only, path-free, restored only where a record is missing."""

import json
import re
from pathlib import Path

import pytest

from pose2pitch.research import published
from pose2pitch.research.experiment import ExperimentRun, load_evidence_run


def _record(root: Path, key: str, run: dict[str, object], metrics: dict[str, object], readme: str = "# T\n") -> None:
    """Write one synthetic experiment record under root."""
    folder: Path = root / key
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps(run), encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    top: Path = root / key.split("/")[0]
    if not (top / "README.md").exists():
        (top / "README.md").write_text(readme, encoding="utf-8")


def test_committed_bundle_is_aggregate_and_path_free():
    """The shipped bundle holds no row-level keys, local paths or command arguments."""
    text: str = published.BUNDLE.read_text(encoding="utf-8")
    document: dict[str, object] = json.loads(text)
    records: object = document["records"]
    assert isinstance(records, dict) and records
    for entry in records.values():
        assert not published.contains_row_keys(entry["metrics"])
        assert set(entry["run"]) <= set(published.RUN_FIELDS) | {"command"}
        assert len(entry["run"].get("command", [])) <= 1
    assert not re.search(r"[A-Za-z]:(?:\\\\|/)|/U[s]ers/|/h[o]me/|Downl[o]ads", text)


def test_bundle_keeps_completed_clean_records_only(tmp_path):
    """Smoke, failed, dirty, superseded and not-evidence runs stay out; arms are kept by relative key."""
    ok: dict[str, object] = {"experiment_id": "exp_20260101_a_v01", "status": "completed", "dirty_worktree": False}
    _record(tmp_path, "exp_20260101_a_v01", {**ok, "command": ["scripts/x.py", "--database", "/p/db"]}, {"m": 1})
    _record(tmp_path, "exp_20260101_a_v01/pose_arm", ok, {"m": 2})
    _record(tmp_path, "exp_20260101_a_v01/smoke", ok, {"m": 3})
    _record(tmp_path, "exp_20260101_b_v01", {**ok, "dirty_worktree": True}, {"m": 4})
    _record(tmp_path, "exp_20260101_c_v01", {**ok, "status": "failed"}, {"m": 5})
    _record(tmp_path, "exp_20260101_d_v01", ok, {"m": 6}, readme="# D\n\n> SUPERSEDED by v02\n")
    _record(tmp_path, "exp_20260101_e_v01", ok, {"not_evidence": True})
    bundle: dict[str, object] = published.build_bundle(tmp_path)
    records: object = bundle["records"]
    assert isinstance(records, dict)
    assert sorted(records) == ["exp_20260101_a_v01", "exp_20260101_a_v01/pose_arm"]
    assert records["exp_20260101_a_v01"]["run"]["command"] == ["x.py"]


def test_bundle_refuses_row_level_metrics(tmp_path):
    """Metrics with an identifier key anywhere cannot be published."""
    ok: dict[str, object] = {"status": "completed", "dirty_worktree": False}
    _record(tmp_path, "exp_20260101_a_v01", ok, {"cases": [{"player_id": 7}]})
    with pytest.raises(ValueError, match="row-level"):
        published.build_bundle(tmp_path)


def test_restore_fills_missing_records_and_never_overwrites(tmp_path):
    """Restored records are evidence-readable; an existing record is left alone; a real run drops the marker."""
    bundle_path: Path = tmp_path / "bundle.json"
    run: dict[str, object] = {"experiment_id": "exp_20260101_a_v01", "status": "completed", "dirty_worktree": False}
    records: dict[str, object] = {
        "exp_20260101_a_v01": {"title": "A", "run": run, "metrics": {"m": 1}},
        "exp_20260101_b_v01": {"title": "B", "run": run, "metrics": {"m": 2}},
    }
    bundle_path.write_text(json.dumps({"version": 1, "records": records}), encoding="utf-8")
    base: Path = tmp_path / "outputs" / "experiments"
    _record(base, "exp_20260101_b_v01", {**run, "seed": 9}, {"m": 99})
    assert published.restore_published_records(tmp_path, bundle_path) == ["exp_20260101_a_v01"]
    assert published.restore_published_records(tmp_path, bundle_path) == []
    found = load_evidence_run(base / "exp_20260101_a_v01")
    assert found is not None and found[1] == {"m": 1}
    assert json.loads((base / "exp_20260101_b_v01" / "metrics.json").read_text(encoding="utf-8")) == {"m": 99}
    assert (base / "exp_20260101_a_v01" / published.MARKER).exists()
    with ExperimentRun("exp_20260101_a_v01", {}, root=base) as rerun:
        rerun.metrics = {"m": 2}
    assert not (base / "exp_20260101_a_v01" / published.MARKER).exists()
