import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import task_register  # noqa: E402


def test_repository_register_is_consistent():
    assert task_register.problems(task_register.load()) == []


def _register(tasks):
    return {"status_vocabulary": ["not_started", "in_progress", "tested", "blocked"], "tasks": tasks}


def test_cycle_unknown_dependency_and_missing_evidence_are_reported(tmp_path):
    register = _register([
        {"id": "A", "depends_on": ["B"], "status": "not_started"},
        {"id": "B", "depends_on": ["A"], "status": "not_started"},
        {"id": "C", "depends_on": ["Z"], "status": "tested", "evidence": ["missing.md"]},
    ])
    found = "\n".join(task_register.problems(register, tmp_path))
    assert "cycle" in found
    assert "unknown dependency Z" in found
    assert "evidence path missing" in found


def test_done_task_cannot_depend_on_open_task(tmp_path):
    (tmp_path / "e.md").write_text("x")
    register = _register([
        {"id": "A", "depends_on": [], "status": "in_progress"},
        {"id": "B", "depends_on": ["A"], "status": "tested", "evidence": ["e.md"]},
    ])
    assert any("dependency A is in_progress" in p for p in task_register.problems(register, tmp_path))
    fixed = copy.deepcopy(register)
    fixed["tasks"][0]["status"] = "tested"
    fixed["tasks"][0]["evidence"] = ["e.md"]
    assert task_register.problems(fixed, tmp_path) == []
    assert task_register.ready(fixed) == []
