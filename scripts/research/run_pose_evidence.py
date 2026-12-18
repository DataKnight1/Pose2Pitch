"""Run the full-pose evidence chain in order, stopping at the first failure.

    python scripts/research/run_pose_evidence.py                               # archives already in data/raw/<id>/
    python scripts/research/run_pose_evidence.py --pose-from 1925299=URL --pose-from 1996435=URL

Steps, each gated on the previous one:
 1. download_data.py           verify both archives against the pinned upstream manifest
 2. process_data.py --force    full-resolution ingest from the verified archives
 3. validate_data.py           strict: no --allow-partial-pose
 4. audit_pose_retention.py    every source pose entry reconciled with the store
 5. materialize_features.py    derived tables (lineage catalog)
 6. run_reachability_xy_baseline.py   XY-only reachability baseline (pre-registered)
 7. run_pass_choice_xy.py      XY-only pass-target choice (pre-registered)
 8. run_pose_coverage.py       pose coverage and missingness (pre-specified)
 9. run_pose_reachability_ablation.py   pose vs XY reachability (pre-registered)
10. run_pass_choice_pose.py    pose arm of the pass-target choice (pre-registered)
11. run_defensive_twin.py      Defensive Twin engagement models (exploratory)
12. run_pad_pc_reachability.py held-out PAD-PC reachability
13. run_layer_validation.py    validation of the match-page layers
14. build_reports.py           post-match reports
15. release_check.py           repository release checks

Every record is written to outputs/experiments/<experiment_id>/ and every report to
outputs/reports/<match_id>/ (both gitignored); docs/research.md explains each experiment.
Experiments record the git state at start, so the worktree must be clean (tracked files)
unless --allow-dirty is given. Evidence runners refuse partial pose themselves; nothing
here relaxes that. Logs go to outputs/logs/pose_evidence/.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable


def steps(pose_from: list[str]) -> list[tuple[str, list[str]]]:
    """The ordered evidence-chain commands, with the `--pose-from` copies passed to the download step."""
    download = [PY, "scripts/pipeline/download_data.py"] + [arg for item in pose_from for arg in ("--pose-from", item)]
    return [
        ("download_verify", download),
        (
            "process_full_pose",
            [PY, "scripts/pipeline/process_data.py", "--force", "--pose-source", "archive", "--skip-assets"],
        ),
        ("validate_strict", [PY, "scripts/pipeline/validate_data.py"]),
        (
            "pose_retention_audit",
            [
                PY,
                "scripts/pipeline/audit_pose_retention.py",
                "--report",
                "outputs/audit/pose_retention_full_audit.json",
            ],
        ),
        ("materialize", [PY, "scripts/pipeline/materialize_features.py"]),
        ("reachability_xy", [PY, "scripts/research/run_reachability_xy_baseline.py"]),
        ("pass_choice_xy", [PY, "scripts/research/run_pass_choice_xy.py"]),
        ("pose_coverage", [PY, "scripts/research/run_pose_coverage.py"]),
        ("pose_ablation", [PY, "scripts/research/run_pose_reachability_ablation.py"]),
        ("pass_choice_pose", [PY, "scripts/research/run_pass_choice_pose.py"]),
        ("defensive_twin", [PY, "scripts/research/run_defensive_twin.py"]),
        ("pad_pc_reachability", [PY, "scripts/research/run_pad_pc_reachability.py"]),
        ("layer_validation", [PY, "scripts/research/run_layer_validation.py"]),
        ("reports", [PY, "scripts/research/build_reports.py"]),
        ("release_check", [PY, "tools/release_check.py"]),
    ]


def dirty() -> bool:
    """True if tracked files are modified (evidence runs need a clean commit)."""
    out = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return bool(out.strip())


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: run the chain in order, stopping at the first failure."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pose-from", action="append", default=[], metavar="MATCH=PATH_OR_URL")
    parser.add_argument("--from-step", help="resume at this step name (earlier steps are skipped)")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="print the plan only")
    args = parser.parse_args(argv)
    plan = steps(args.pose_from)
    names = [name for name, _ in plan]
    if args.from_step:
        if args.from_step not in names:
            parser.error(f"unknown step {args.from_step!r}; choose from {names}")
        plan = plan[names.index(args.from_step) :]
    if args.dry_run:
        for name, cmd in plan:
            shown = [part.split("?")[0] for part in cmd]  # never echo signed-URL query strings
            print(f"{name:26s} {' '.join(shown[1:])}")
        return 0
    if dirty() and not args.allow_dirty:
        print(
            "[FAIL] tracked files have uncommitted changes; commit first so experiment records name a clean commit "
            "(or pass --allow-dirty)"
        )
        return 1
    logs = ROOT / "outputs" / "logs" / "pose_evidence"
    logs.mkdir(parents=True, exist_ok=True)
    for name, cmd in plan:
        started = time.perf_counter()
        log = logs / f"{name}.log"
        print(f"[RUN ] {name} ...", flush=True)
        with log.open("w", encoding="utf-8") as fh:
            code = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT, check=False).returncode
        took = time.perf_counter() - started
        if code != 0:
            print(f"[FAIL] {name} exited {code} after {took:.0f} s; see {log.relative_to(ROOT)}")
            return 1
        print(f"[ OK ] {name} ({took:.0f} s)")
    print("[DONE] evidence chain complete; records are in outputs/experiments/ and reports in outputs/reports/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
