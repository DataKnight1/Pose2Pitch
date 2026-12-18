"""The launcher skips its setup only while nothing it depends on has changed (scripts/pipeline/launch_ready.py)."""

import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
launch_ready = importlib.import_module("launch_ready")


def _project(root: Path) -> Path:
    """A minimal synthetic project: settings, requirements, code and a processed store."""
    (root / "config").mkdir(parents=True)
    (root / "config" / "settings.json").write_text(json.dumps({"database": "data/processed/store.duckdb"}))
    (root / "requirements.txt").write_text("fastapi==1.0\n")
    for folder in ("scripts", "pose2pitch"):
        (root / folder).mkdir()
        (root / folder / "module.py").write_text("VALUE = 1\n")
    store: Path = root / "data" / "processed" / "store.duckdb"
    store.parent.mkdir(parents=True)
    store.write_bytes(b"store")
    return root


def test_without_a_stamp_the_setup_runs(tmp_path: Path) -> None:
    root: Path = _project(tmp_path)
    assert not launch_ready.is_ready(root)


def test_a_fresh_stamp_lets_the_app_start_at_once(tmp_path: Path) -> None:
    root: Path = _project(tmp_path)
    assert launch_ready.write_stamp(root)
    assert launch_ready.is_ready(root)


def test_any_change_after_the_stamp_runs_the_setup_again(tmp_path: Path) -> None:
    changes: dict[str, str] = {
        "requirements.txt": "fastapi==2.0\n",
        "pose2pitch/module.py": "VALUE = 2\n",
        "scripts/module.py": "VALUE = 3\n",
        "config/settings.json": json.dumps({"database": "data/processed/store.duckdb", "matches": [1]}),
        "Players/1.webp": "photo",
    }
    for index, (name, text) in enumerate(changes.items()):
        root: Path = _project(tmp_path / str(index))
        assert launch_ready.write_stamp(root)
        target: Path = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        assert not launch_ready.is_ready(root), name


def test_a_rebuilt_store_runs_the_setup_again(tmp_path: Path) -> None:
    root: Path = _project(tmp_path)
    assert launch_ready.write_stamp(root)
    (root / "data" / "processed" / "store.duckdb").write_bytes(b"rebuilt store")
    assert not launch_ready.is_ready(root)


def test_without_a_store_there_is_no_stamp(tmp_path: Path) -> None:
    root: Path = _project(tmp_path)
    assert launch_ready.write_stamp(root)
    (root / "data" / "processed" / "store.duckdb").unlink()
    assert not launch_ready.write_stamp(root)
    assert not launch_ready.stamp_path(root).exists()
    assert not launch_ready.is_ready(root)
