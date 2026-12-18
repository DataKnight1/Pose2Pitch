"""Published experiment results: an aggregate snapshot of the recorded evidence runs.

Experiment records are generated into the gitignored `outputs/experiments/` folder by
`scripts/research/run_pose_evidence.py`. A fresh clone, the public demo and CI have no records, so the
results pages would be empty. `published_results.json` holds the aggregate metrics of each completed,
non-superseded run (no player, event or timestamp values) and a whitelisted subset of its run record.
`restore_published_records` writes it back as records for every experiment that has none, marked with
`PUBLISHED_SNAPSHOT`; a real rerun replaces them (docs/research.md).
"""

from __future__ import annotations

import json
from pathlib import Path

from pose2pitch.config import ROOT

BUNDLE: Path = Path(__file__).with_name("published_results.json")
MARKER: str = "PUBLISHED_SNAPSHOT"
RUN_FIELDS: tuple[str, ...] = (
    "experiment_id",
    "status",
    "started_at_unix",
    "finished_at_unix",
    "seed",
    "config_sha256",
    "git_commit",
    "dirty_worktree",
)
ROW_KEYS: frozenset[str] = frozenset({"player_id", "event_id", "timestamp_ms", "carrier_id", "team_id"})


def contains_row_keys(value: object) -> bool:
    """Whether a JSON document holds any row-level identifier key, at any depth."""
    if isinstance(value, dict):
        return any(key in ROW_KEYS or contains_row_keys(item) for key, item in value.items())
    if isinstance(value, list):
        return any(contains_row_keys(item) for item in value)
    return False


def published_run(run: dict[str, object]) -> dict[str, object]:
    """The whitelisted, path-free part of a run record, with the command reduced to its script name."""
    kept: dict[str, object] = {key: run[key] for key in RUN_FIELDS if key in run}
    command: object = run.get("command")
    if isinstance(command, list) and command:
        kept["command"] = [Path(str(command[0])).name]
    return kept


def build_bundle(records: Path) -> dict[str, object]:
    """Collect every completed, clean, non-superseded, non-smoke record under `records`.

    Raises:
        ValueError: if a metrics document holds row-level identifier keys.
    """
    bundle: dict[str, object] = {}
    for run_file in sorted(records.glob("exp_*/**/run.json")):
        folder: Path = run_file.parent
        relative: str = folder.relative_to(records).as_posix()
        top: Path = records / relative.split("/")[0]
        readme: Path = top / "README.md"
        readme_text: str = readme.read_text(encoding="utf-8") if readme.exists() else ""
        if "smoke" in relative.split("/") or "SUPERSEDED" in readme_text:
            continue
        run: dict[str, object] = json.loads(run_file.read_text(encoding="utf-8"))
        metrics_file: Path = folder / "metrics.json"
        if run.get("status") != "completed" or run.get("dirty_worktree") or not metrics_file.exists():
            continue
        metrics: dict[str, object] = json.loads(metrics_file.read_text(encoding="utf-8"))
        if metrics.get("not_evidence"):
            continue
        if contains_row_keys(metrics):
            raise ValueError(f"{relative}: metrics hold row-level keys and cannot be published")
        title: str = next((line.lstrip("# ").strip() for line in readme_text.splitlines() if line.startswith("#")), "")
        bundle[relative] = {"title": title, "run": published_run(run), "metrics": metrics}
    return {"version": 1, "records": bundle}


def restore_published_records(root: Path = ROOT, bundle_path: Path = BUNDLE) -> list[str]:
    """Write each published record whose folder under `root/outputs/experiments` has no `run.json` yet.

    Returns:
        The record keys that were written.
    """
    if not bundle_path.exists():
        return []
    document: dict[str, object] = json.loads(bundle_path.read_text(encoding="utf-8"))
    records: object = document.get("records")
    if not isinstance(records, dict):
        return []
    base: Path = root / "outputs" / "experiments"
    written: list[str] = []
    for key, entry in sorted(records.items()):
        folder: Path = base / str(key)
        if (folder / "run.json").exists() or not isinstance(entry, dict):
            continue
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.json").write_text(json.dumps(entry["run"], indent=2) + "\n", encoding="utf-8")
        (folder / "metrics.json").write_text(json.dumps(entry["metrics"], indent=2) + "\n", encoding="utf-8")
        (folder / MARKER).write_text("Published aggregate snapshot; rerun the evidence pipeline to regenerate.\n")
        if "/" not in str(key) and not (folder / "README.md").exists():
            note: str = "Published aggregate snapshot of the recorded run. See docs/research.md."
            (folder / "README.md").write_text(f"# {entry.get('title') or key}\n\n{note}\n", encoding="utf-8")
        written.append(str(key))
    return written
