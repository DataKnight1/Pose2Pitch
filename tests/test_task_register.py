"""Task register validation (tools/task_register.py)."""

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import task_register  # noqa: E402


def test_repository_register_is_consistent():
    assert task_register.problems(task_register.load()) == []


def _register(tasks):
    """A minimal register with the given tasks."""
    return {"status_vocabulary": ["not_started", "in_progress", "tested", "blocked"], "tasks": tasks}


def _record(root, text):
    """Write an execution record with the given text under `root`."""
    (root / "delivery").mkdir(exist_ok=True)
    (root / "delivery" / "EXECUTION_RECORD.md").write_text(text)


def test_cycle_unknown_dependency_and_missing_evidence_are_reported(tmp_path):
    register = _register(
        [
            {"id": "A", "depends_on": ["B"], "status": "not_started"},
            {"id": "B", "depends_on": ["A"], "status": "not_started"},
            {"id": "C", "depends_on": ["Z"], "status": "tested", "evidence": ["missing.md"]},
        ]
    )
    found = "\n".join(task_register.problems(register, tmp_path))
    assert "cycle" in found
    assert "unknown dependency Z" in found
    assert "evidence path missing" in found


def test_done_task_cannot_depend_on_open_task(tmp_path):
    (tmp_path / "e.md").write_text("x")
    (tmp_path / "delivery").mkdir()
    (tmp_path / "delivery" / "EXECUTION_RECORD.md").write_text("### A\n### B\n")
    register = _register(
        [
            {"id": "A", "depends_on": [], "status": "in_progress"},
            {"id": "B", "depends_on": ["A"], "status": "tested", "evidence": ["e.md"]},
        ]
    )
    assert any("dependency A is in_progress" in p for p in task_register.problems(register, tmp_path))
    fixed = copy.deepcopy(register)
    fixed["tasks"][0]["status"] = "tested"
    fixed["tasks"][0]["evidence"] = ["e.md"]
    assert task_register.problems(fixed, tmp_path) == []
    assert task_register.ready(fixed) == []


def test_evidence_paths_are_checked_for_every_status_and_must_be_relative(tmp_path):
    register = _register(
        [
            {"id": "A", "depends_on": [], "status": "not_started", "evidence": ["planned.md"]},
            {"id": "B", "depends_on": [], "status": "blocked", "evidence": ["../outside.md", "/abs.md"]},
        ]
    )
    found = "\n".join(task_register.problems(register, tmp_path))
    assert "A: evidence path missing: planned.md" in found
    assert "B: evidence path must be repository-relative POSIX: ../outside.md" in found
    assert "B: evidence path must be repository-relative POSIX: /abs.md" in found


def test_done_tasks_need_an_execution_record_entry(tmp_path):
    (tmp_path / "e.md").write_text("x")
    tasks = [{"id": f"P3-0{i}", "depends_on": [], "status": "tested", "evidence": ["e.md"]} for i in (1, 2, 3)]
    tasks.append({"id": "P5-02", "depends_on": [], "status": "tested", "evidence": ["e.md"]})
    tasks.append({"id": "P7-01", "depends_on": [], "status": "tested", "evidence": ["e.md"]})
    register = _register(tasks)
    assert "execution record missing: delivery/EXECUTION_RECORD.md" in task_register.problems(register, tmp_path)
    _record(tmp_path, "### P3-01..P3-03 — a range\n### P5 — a phase heading\n")
    assert task_register.problems(register, tmp_path) == ["P7-01: no entry in delivery/EXECUTION_RECORD.md"]


def test_evidence_must_be_tracked_in_a_git_work_tree(tmp_path):
    import subprocess

    (tmp_path / "tracked.md").write_text("x")
    (tmp_path / "local.md").write_text("x")
    _record(tmp_path, "### A\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "tracked.md", "delivery"], check=True)
    register = _register([{"id": "A", "depends_on": [], "status": "tested", "evidence": ["tracked.md", "local.md"]}])
    assert task_register.problems(register, tmp_path) == ["A: evidence path not tracked by Git: local.md"]
