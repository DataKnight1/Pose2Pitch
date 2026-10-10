"""Validate and render the live task register (delivery/tasks.json).

Part of the authoritative hierarchy in AGENTS.md (procedure:
docs/development/AGENT_WORKFLOW.md). It enforces: known statuses, known dependencies,
an acyclic graph, evidence for any task at or beyond `implementation_complete`,
evidence paths that are repository-relative, exist and are tracked by Git (for every
status), that no task is marked done while a dependency is still open, and that every
done task has an entry in delivery/EXECUTION_RECORD.md.

    python tools/task_register.py check
    python tools/task_register.py board
    python tools/task_register.py ready
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "delivery" / "tasks.json"
RECORD = "delivery/EXECUTION_RECORD.md"
DONE = {"implementation_complete", "tested", "scientifically_validated", "human_review_required", "fully_accepted"}
EVIDENCED = DONE


def load(path: Path = REGISTER) -> dict:
    """Read the task register JSON."""
    return json.loads(path.read_text(encoding="utf-8"))


def _tracked(root: Path) -> set[str] | None:
    """Tracked paths when `root` is a Git work tree (evidence must be committed); None otherwise."""
    result = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=False)
    inside = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
    ).stdout.strip()
    if result.returncode or not inside or Path(inside).resolve() != root.resolve():
        return None
    return set(result.stdout.splitlines())


def recorded_ids(text: str) -> tuple[set[str], set[str]]:
    """Task ids named in the execution record, including `Pn-aa..Pn-bb` ranges; phases with a `Pn —` heading."""
    ids = set(re.findall(r"\bP\d-\d{2}\b", text))
    for phase, lo, hi in re.findall(r"\b(P\d)-(\d{2})\.\.P\d-(\d{2})\b", text):
        ids |= {f"{phase}-{n:02d}" for n in range(int(lo), int(hi) + 1)}
    phases = set(re.findall(r"^#{2,4} (P\d) —", text, flags=re.MULTILINE))
    return ids, phases


def problems(register: dict, root: Path = ROOT) -> list[str]:
    """Every consistency problem of the register (statuses, dependencies, evidence, record coverage, cycles)."""
    statuses = set(register["status_vocabulary"])
    tasks = {task["id"]: task for task in register["tasks"]}
    tracked = _tracked(root)
    found: list[str] = []
    if len(tasks) != len(register["tasks"]):
        found.append("duplicate task ids")
    for task in register["tasks"]:
        if task["status"] not in statuses:
            found.append(f"{task['id']}: unknown status {task['status']!r}")
        for dep in task["depends_on"]:
            if dep not in tasks:
                found.append(f"{task['id']}: unknown dependency {dep}")
        if task["status"] in EVIDENCED and not task.get("evidence"):
            found.append(f"{task['id']}: status {task['status']} requires evidence")
        for rel in task.get("evidence", []):
            if PurePosixPath(rel).is_absolute() or ".." in PurePosixPath(rel).parts or "\\" in rel:
                found.append(f"{task['id']}: evidence path must be repository-relative POSIX: {rel}")
            elif not (root / rel).exists():
                found.append(f"{task['id']}: evidence path missing: {rel}")
            elif (
                tracked is not None
                and rel not in tracked
                and not any(t.startswith(rel.rstrip("/") + "/") for t in tracked)
            ):
                found.append(f"{task['id']}: evidence path not tracked by Git: {rel}")
        if task["status"] in DONE:
            for dep in task["depends_on"]:
                if dep in tasks and tasks[dep]["status"] not in DONE:
                    found.append(
                        f"{task['id']}: marked {task['status']} but dependency {dep} is {tasks[dep]['status']}"
                    )
    record = root / RECORD
    done = [t["id"] for t in register["tasks"] if t["status"] in DONE]
    if done and not record.exists():
        found.append(f"execution record missing: {RECORD}")
    elif done:
        text = record.read_text(encoding="utf-8")
        ids, phases = recorded_ids(text)
        for tid in done:
            named = tid in ids or re.search(rf"(?<![\w-]){re.escape(tid)}(?![\w-])", text)
            if not named and tid.split("-")[0] not in phases:
                found.append(f"{tid}: no entry in {RECORD}")
    # cycle detection (iterative DFS colouring)
    colour = {tid: 0 for tid in tasks}
    for start in tasks:
        if colour[start]:
            continue
        stack = [(start, iter(tasks[start]["depends_on"]))]
        colour[start] = 1
        while stack:
            node, deps = stack[-1]
            dep = next((d for d in deps if d in tasks), None)
            if dep is None:
                colour[node] = 2
                stack.pop()
            elif colour[dep] == 1:
                found.append(f"dependency cycle through {node} -> {dep}")
                colour[dep] = 2
            elif colour[dep] == 0:
                colour[dep] = 1
                stack.append((dep, iter(tasks[dep]["depends_on"])))
    return found


def ready(register: dict) -> list[str]:
    """Ids of tasks that can start: not started or ready, with every dependency done."""
    tasks = {task["id"]: task for task in register["tasks"]}
    return [
        t["id"]
        for t in register["tasks"]
        if t["status"] in {"not_started", "ready"} and all(tasks[d]["status"] in DONE for d in t["depends_on"])
    ]


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: `check`, `board` or `ready`."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "board", "ready"])
    args = parser.parse_args(argv)
    register = load()
    if args.command == "check":
        found = problems(register)
        for item in found:
            print(f"[FAIL] {item}")
        if not found:
            print(f"[OK] {len(register['tasks'])} tasks; register consistent")
        return 1 if found else 0
    if args.command == "ready":
        print("\n".join(ready(register)))
        return 0
    for task in register["tasks"]:
        deps = ",".join(task["depends_on"]) or "-"
        print(f"{task['id']:6s} {task['status']:26s} deps={deps:20s} {task['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
