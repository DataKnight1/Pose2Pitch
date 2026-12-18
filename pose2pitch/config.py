"""Repository paths and settings, loaded once from `config/settings.json` (docs/development.md)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_PATH = ROOT / "config" / "settings.json"


def load_settings() -> dict[str, Any]:
    """Read `config/settings.json` and add the absolute `root` and `database_path`."""
    with SETTINGS_PATH.open("r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["root"] = str(ROOT)
    cfg["database_path"] = str(ROOT / cfg["database"])
    return cfg


SETTINGS = load_settings()
