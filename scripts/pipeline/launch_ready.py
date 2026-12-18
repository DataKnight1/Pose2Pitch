"""Decide whether `RUN_DEFENSIVE_TWIN.bat` can start the app at once, without its setup steps.

    python scripts/pipeline/launch_ready.py --check   # exit 0 when nothing changed since the last full setup
    python scripts/pipeline/launch_ready.py --stamp   # record the current state after a full setup succeeded

The setup (dependencies, download checks, processing, derived tables, local assets) takes
about a minute even when everything is current. The stamp records what that setup used:
the requirements, the settings, the Python version, the code that builds the store, the
optional local photos and logos, and the size and modification time of the processed
store. Any difference, or a missing stamp or store, means the full setup runs again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parents[2]
STAMP_VERSION: int = 1


def _hash_files(paths: list[Path], root: Path) -> str:
    """SHA-256 over the relative names and contents of the given files, in name order."""
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _list_folder(folder: Path, root: Path) -> list[str]:
    """Relative name, size and modification time of every file under a folder (empty if absent)."""
    if not folder.is_dir():
        return []
    entries: list[str] = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        status = path.stat()
        entries.append(f"{path.relative_to(root).as_posix()}:{status.st_size}:{status.st_mtime_ns}")
    return entries


def current_state(root: Path) -> dict[str, object] | None:
    """What the setup depends on now, or `None` when the processed store does not exist."""
    settings: dict[str, object] = json.loads((root / "config" / "settings.json").read_text(encoding="utf-8"))
    store: Path = root / str(settings["database"])
    if not store.is_file():
        return None
    code: list[Path] = sorted((root / "scripts").rglob("*.py")) + sorted((root / "pose2pitch").rglob("*.py"))
    status = store.stat()
    return {
        "stamp_version": STAMP_VERSION,
        "python": sys.version,
        "requirements": _hash_files([root / "requirements.txt"], root),
        "settings": _hash_files([root / "config" / "settings.json"], root),
        "code": _hash_files(code, root),
        "local_assets": _list_folder(root / "Players", root) + _list_folder(root / "Club Logos", root),
        "store": {"path": store.relative_to(root).as_posix(), "bytes": status.st_size, "mtime_ns": status.st_mtime_ns},
    }


def stamp_path(root: Path) -> Path:
    """Where the stamp lives: next to the processed store, which Git ignores."""
    return root / "data" / "processed" / "launch_ready.json"


def is_ready(root: Path) -> bool:
    """True when a stamp exists and equals the current state."""
    try:
        recorded: object = json.loads(stamp_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    state: dict[str, object] | None = current_state(root)
    return state is not None and recorded == state


def write_stamp(root: Path) -> bool:
    """Record the current state; False (and no stamp) when the store does not exist."""
    state: dict[str, object] | None = current_state(root)
    target: Path = stamp_path(root)
    if state is None:
        target.unlink(missing_ok=True)
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    """Parse `--check` or `--stamp` and return the exit status."""
    parser = argparse.ArgumentParser(description="Skip the launcher's setup when nothing has changed")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="exit 0 when the last full setup is still current")
    action.add_argument("--stamp", action="store_true", help="record the state after a successful full setup")
    args: argparse.Namespace = parser.parse_args(argv)
    if args.check:
        return 0 if is_ready(ROOT) else 1
    return 0 if write_stamp(ROOT) else 1


if __name__ == "__main__":
    sys.exit(main())
