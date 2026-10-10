"""Validate and render the reconciled delivery register (delivery/tasks.json).

The external Agent Delivery Kit orchestrator was not available; this is the local
equivalent. It enforces: known statuses, known dependencies, an acyclic graph,
evidence files that exist for any task at or beyond `implementation_complete`, and
that no task is marked done while a dependency is still open.

    python tools/task_register.py check
    python tools/task_register.py board
    python tools/task_register.py ready
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "delivery" / "tasks.json"
DONE = {"implementation_complete", "tested", "scientifically_validated", "human_review_required", "fully_accepted"}
EVIDENCED = DONE


def load(path: Path = REGISTER) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def problems(register: dict, root: Path = ROOT) -> list[str]:
    statuses = set(register["status_vocabulary"])
    tasks = {task["id"]: task for task in register["tasks"]}
    found: list[str] = []
    if len(tasks) != len(register["tasks"]):
        found.append("duplicate task ids")
    for task in register["tasks"]:
        if task["status"] not in statuses:
            found.append(f"{task['id']}: unknown status {task['status']!r}")
        for dep in task["depends_on"]:
            if dep not in tasks:
                found.append(f"{task['id']}: unknown dependency {dep}")
        if task["status"] in EVIDENCED:
            if not task.get("evidence"):
                found.append(f"{task['id']}: status {task['status']} requires evidence")
            for rel in task.get("evidence", []):
                if not (root / rel).exists():
                    found.append(f"{task['id']}: evidence path missing: {rel}")
        if task["status"] in DONE:
            for dep in task["depends_on"]:
                if dep in tasks and tasks[dep]["status"] not in DONE:
                    found.append(f"{task['id']}: marked {task['status']} but dependency {dep} is {tasks[dep]['status']}")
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
    tasks = {task["id"]: task for task in register["tasks"]}
    return [t["id"] for t in register["tasks"]
            if t["status"] in {"not_started", "ready"}
            and all(tasks[d]["status"] in DONE for d in t["depends_on"])]


def main(argv: list[str] | None = None) -> int:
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
