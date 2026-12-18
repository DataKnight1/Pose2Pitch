"""Reproducible experiment records (docs/research.md).

Each run writes, under `outputs/experiments/<experiment_id>/`:

* `run.json`            – git commit + dirty flag, command, seed, timestamps, versions;
* `params.json`         – the pre-registered configuration (and its SHA-256);
* `data_manifest.json`  – input file hashes and lineage from the processed store;
* `environment.json`    – Python and package versions;
* `metrics.json`        – results, sample counts and split definition.

JSON replaces the spec's `params.yaml`/`environment.txt` to avoid a YAML dependency.
The report (`README.md`) is written by the experiment author and must state the
pre-registered hypothesis, success criteria and limitations. Raw data never enters
an experiment folder.
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path
from types import TracebackType
from typing import Any

import duckdb

from pose2pitch.config import ROOT

ID_PATTERN = re.compile(r"^exp_\d{8}_[a-z0-9_]+_v\d{2}$")
PACKAGES = ("duckdb", "numpy", "fastapi", "starlette")


def canonical_json(value: Any) -> str:
    """Deterministic compact JSON (sorted keys), used for hashing parameters."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def sha256_text(text: str) -> str:
    """Hex SHA-256 of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def git_state(root: Path = ROOT) -> dict[str, Any]:
    """Current commit and whether tracked files are modified (`dirty_worktree`)."""

    def run(*args: str) -> str:
        """Run a git command in `root` and return its stripped output."""
        return subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
        ).stdout.strip()

    commit = run("rev-parse", "HEAD") or None
    dirty = bool(run("status", "--porcelain", "--untracked-files=no"))
    return {"git_commit": commit, "dirty_worktree": dirty}


def environment() -> dict[str, Any]:
    """Python, platform and key package versions for `environment.json`."""
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return {"python": sys.version.split()[0], "platform": platform.platform(), "packages": versions}


def data_manifest(con: duckdb.DuckDBPyConnection, match_ids: list[int]) -> dict[str, Any]:
    """Lineage of every input file from the store's `source_files` table."""
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    files = []
    if "source_files" in tables:
        files = [
            dict(zip(("match_id", "role", "file_name", "bytes", "sha256", "upstream_revision", "verified_against"), r))
            for r in con.execute(
                """SELECT match_id, role, file_name, bytes, sha256, upstream_revision, verified_against
                        FROM source_files WHERE match_id IN (SELECT UNNEST(?)) ORDER BY match_id, role""",
                [match_ids],
            ).fetchall()
        ]
    pose = {}
    for match_id in match_ids:
        roles = {f["role"] for f in files if f["match_id"] == match_id}
        pose[str(match_id)] = (
            "full" if "bodypose" in roles else "sample" if "bodypose_sample" in roles else "unavailable"
        )
    return {
        "match_ids": match_ids,
        "files": files,
        "pose_status": pose,
        "manifest_sha256": sha256_text(canonical_json(files)),
    }


def experiment_dir(folder: Path) -> Path | None:
    """The `outputs/experiments/<experiment_id>` folder containing `folder` (itself or an arm/smoke/posthoc child)."""
    for candidate in (folder, *folder.parents):
        if ID_PATTERN.match(candidate.name):
            return candidate
    return None


def load_evidence_run(folder: Path) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """`(run, metrics)` when `folder` holds citable evidence (docs/research.md, "What counts as evidence"), else None.

    Evidence means: `run.json` completed and started on a clean worktree, `metrics.json` present and not
    `not_evidence` (smoke runs), and the experiment README not marked SUPERSEDED. This is the one rule used by
    Insights, Match Studio and the post-match reports.
    """
    try:
        run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if run.get("status") != "completed" or run.get("dirty_worktree") or metrics.get("not_evidence"):
        return None
    home = experiment_dir(folder)
    readme = (home or folder) / "README.md"
    if readme.exists() and "SUPERSEDED" in readme.read_text(encoding="utf-8"):
        return None
    return run, metrics


class ExperimentRun:
    """Write one reproducible run record. Use as a context manager."""

    def __init__(
        self,
        experiment_id: str,
        params: dict[str, Any],
        *,
        seed: int | None = None,
        root: Path | None = None,
        command: list[str] | None = None,
        folder: Path | None = None,
    ) -> None:
        """Validate the experiment id and prepare the record folder (`outputs/experiments/<id>/` by default).

        Raises:
            ValueError: if the id does not match `exp_YYYYMMDD_<slug>_vNN`.
        """
        if not ID_PATTERN.match(experiment_id):
            raise ValueError(f"experiment id {experiment_id!r} must match exp_YYYYMMDD_<slug>_vNN")
        self.experiment_id = experiment_id
        self.params = params
        self.seed = seed
        self.folder = folder or (root or ROOT / "outputs" / "experiments") / experiment_id
        self.command = command or sys.argv
        self.started = time.time()
        self.metrics: dict[str, Any] = {}
        self.manifest: dict[str, Any] | None = None

    def __enter__(self) -> "ExperimentRun":
        """Create the folder and capture the git state at the start of the run."""
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "PUBLISHED_SNAPSHOT").unlink(missing_ok=True)  # a real run replaces a published snapshot
        # Code identity is captured when the run starts: later edits must not relabel it.
        self.git_at_start = git_state()
        return self

    def record_inputs(self, con: duckdb.DuckDBPyConnection, match_ids: list[int]) -> dict[str, Any]:
        """Record the input files and lineage of the matches in the data manifest."""
        self.manifest = data_manifest(con, match_ids)
        return self.manifest

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, _tb: TracebackType | None
    ) -> None:
        """Write the run record; `metrics.json` only if the run completed without an exception."""
        status = "failed" if exc_type else "completed"
        params_text = canonical_json(self.params)
        run = {
            "experiment_id": self.experiment_id,
            "status": status,
            "error": None if exc is None else repr(exc),
            "started_at_unix": int(self.started),
            "finished_at_unix": int(time.time()),
            "command": [str(c) for c in self.command],
            "seed": self.seed,
            "config_sha256": sha256_text(params_text),
            **(self.git_at_start if hasattr(self, "git_at_start") else git_state()),
            "git_state_at_exit": git_state(),
        }
        self._write("run.json", run)
        self._write("params.json", self.params)
        self._write("environment.json", environment())
        if self.manifest is not None:
            self._write("data_manifest.json", self.manifest)
        if status == "completed":
            self._write("metrics.json", self.metrics)

    def _write(self, name: str, payload: Any) -> None:
        """Write one JSON file of the record."""
        (self.folder / name).write_text(
            json.dumps(payload, indent=2, sort_keys=False, default=str) + "\n", encoding="utf-8"
        )
