"""Every command line answers `--help` without side effects.

A runner without argument parsing would start a real run on `--help` and rewrite its
committed experiment record in the working tree. That happened once during the
2026-10-10 repository consolidation (restored from Git before any commit).
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPERS = {"common.py", "portal_simulation.py", "pose_validation.py"}
HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


def _commands() -> list[Path]:
    """Every command-line script (browser checks only when Playwright is installed)."""
    paths = sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "scripts" / "experiments").glob("*.py"))
    paths += sorted((ROOT / "tools").glob("*.py"))
    return [p for p in paths if p.name not in HELPERS and (HAS_PLAYWRIGHT or not p.name.startswith("verify_"))]


def _tracked_changes() -> str:
    """`git status` of the folders a command could write evidence into."""
    return subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain", "--", "experiments", "artifacts", "delivery", "data"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout


def test_every_command_line_prints_help_and_writes_nothing():
    before = _tracked_changes()
    procs = {
        p: subprocess.Popen(
            [sys.executable, str(p), "--help"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        for p in _commands()
    }
    failures = []
    for path, proc in procs.items():
        try:
            out, err = proc.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            proc.kill()
            failures.append(f"{path.relative_to(ROOT)}: no answer to --help within 120 s (did it start a run?)")
            continue
        if proc.returncode != 0 or "usage" not in out.lower():
            failures.append(f"{path.relative_to(ROOT)}: exit {proc.returncode}: {err.strip()[-300:]}")
    assert not failures, "\n".join(failures)
    assert _tracked_changes() == before
