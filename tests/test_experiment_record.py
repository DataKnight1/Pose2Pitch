"""Experiment records (pose2pitch/research/experiment.py): ids, provenance, failures and the evidence rule."""

import json

import duckdb
import pytest

from pose2pitch.research.experiment import ExperimentRun, canonical_json, data_manifest, sha256_text


def test_id_pattern_is_enforced(tmp_path):
    with pytest.raises(ValueError):
        ExperimentRun("my experiment", {}, root=tmp_path)


def test_run_record_contains_provenance(tmp_path):
    with duckdb.connect(":memory:") as con:
        con.execute(
            (
                "CREATE TABLE source_files (match_id BIGINT, role VARCHAR, file_name VARCHAR, bytes BIGINT, sha256 "
                "VARCHAR, upstream_revision VARCHAR, verified_against VARCHAR, recorded_unix BIGINT)"
            )
        )
        con.execute("INSERT INTO source_files VALUES (1, 'tracking', 't.jsonl', 10, 'abc', 'rev', 'lfs_oid', 0)")
        with ExperimentRun(
            "exp_20261010_unit_test_v01", {"h": [0.5, 1.0]}, seed=7, root=tmp_path, command=["x"]
        ) as run:
            manifest = run.record_inputs(con, [1, 2])
            run.metrics = {"n": 3}
    folder = tmp_path / "exp_20261010_unit_test_v01"
    record = json.loads((folder / "run.json").read_text())
    assert record["status"] == "completed" and record["seed"] == 7
    assert record["config_sha256"] == sha256_text(canonical_json({"h": [0.5, 1.0]}))
    assert "git_commit" in record and "dirty_worktree" in record
    assert json.loads((folder / "metrics.json").read_text()) == {"n": 3}
    assert manifest["pose_status"] == {"1": "unavailable", "2": "unavailable"}
    assert json.loads((folder / "data_manifest.json").read_text())["files"][0]["verified_against"] == "lfs_oid"


def test_failed_run_records_error_and_no_metrics(tmp_path):
    with pytest.raises(RuntimeError):
        with ExperimentRun("exp_20261010_fail_case_v01", {}, root=tmp_path) as run:
            run.metrics = {"should": "not be written"}
            raise RuntimeError("boom")
    folder = tmp_path / "exp_20261010_fail_case_v01"
    assert json.loads((folder / "run.json").read_text())["status"] == "failed"
    assert not (folder / "metrics.json").exists()


def test_manifest_without_lineage_table():
    with duckdb.connect(":memory:") as con:
        assert data_manifest(con, [5])["pose_status"] == {"5": "unavailable"}


def test_git_state_is_captured_at_start(tmp_path, monkeypatch):
    from pose2pitch.research import experiment

    states = iter([{"git_commit": "abc", "dirty_worktree": False}, {"git_commit": "abc", "dirty_worktree": True}])
    monkeypatch.setattr(experiment, "git_state", lambda: next(states))
    with ExperimentRun("exp_20261010_git_capture_v01", {}, root=tmp_path):
        pass
    record = json.loads((tmp_path / "exp_20261010_git_capture_v01" / "run.json").read_text())
    assert record["dirty_worktree"] is False and record["git_state_at_exit"]["dirty_worktree"] is True


def test_load_evidence_run_applies_the_single_evidence_rule(tmp_path):
    """docs/research.md 'What counts as evidence': completed, clean, not a smoke run, not superseded."""
    from pose2pitch.research.experiment import load_evidence_run

    def record(folder, run=None, metrics=None, readme=None):
        """Write a run record with optional overrides, metrics and README."""
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.json").write_text(json.dumps({"status": "completed", "dirty_worktree": False, **(run or {})}))
        if metrics is not False:
            (folder / "metrics.json").write_text(json.dumps(metrics or {"value": 1}))
        if readme:
            (folder / "README.md").write_text(readme)
        return folder

    good = record(tmp_path / "exp_20261010_good_v01", readme="# plan\n")
    assert load_evidence_run(good) == ({"status": "completed", "dirty_worktree": False}, {"value": 1})
    assert load_evidence_run(tmp_path / "exp_20261010_missing_v01") is None
    assert load_evidence_run(record(tmp_path / "exp_20261010_failed_v01", run={"status": "failed"})) is None
    assert load_evidence_run(record(tmp_path / "exp_20261010_dirty_v01", run={"dirty_worktree": True})) is None
    assert load_evidence_run(record(tmp_path / "exp_20261010_nometrics_v01", metrics=False)) is None
    assert load_evidence_run(record(good / "smoke", metrics={"not_evidence": True})) is None
    old = record(tmp_path / "exp_20261010_old_v01", readme="**SUPERSEDED** by v02\n")
    assert load_evidence_run(old) is None
    assert load_evidence_run(record(old / "pose_arm")) is None  # an arm inherits its experiment's status
    assert load_evidence_run(record(good / "pose_arm")) is not None
