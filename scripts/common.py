"""Shared helpers of the command-line scripts: repository root on `sys.path`, settings, logging and Lab URLs."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # Playwright is needed only by the live browser checks.
    from playwright.sync_api import Page

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def settings() -> dict[str, Any]:
    """Load `config/settings.json`."""
    with (ROOT / "config" / "settings.json").open("r", encoding="utf-8") as fh:
        return json.load(fh)


def setup_logging(name: str = "bootstrap") -> logging.Logger:
    """Logger that writes to the console and to `logs/<name>.log` (handlers added once)."""
    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        logger.addHandler(console)
        file_handler = logging.FileHandler(log_dir / f"{name}.log", encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    return logger


# Research Lab navigation for the live browser checks (ux_v2, docs/spec/32). The former
# top-level dashboard views now live in Research Lab sections.
LEGACY_VIEWS = {
    "match": "workspace",
    "tactical": "workspace",
    "player": "workspace",
    "pose": "workspace",
    "workspace": "workspace",
    "metrics": "metrics",
    "readers": "readers",
}
LAB_SECTIONS = {"workspace": "replay", "metrics": "demand", "readers": "readers"}


def lab_url(base: str, section: str = "replay") -> str:
    """URL of a Research Lab section on a running server (live browser checks)."""
    return f"{base.rstrip('/')}/#/lab/{section}"


def open_legacy_view(page: Page, view: str) -> str:
    """Open the Research Lab section hosting a former dashboard view; returns its data-active-view."""
    active = LEGACY_VIEWS[view]
    page.evaluate("hash => { location.hash = hash; }", f"#/lab/{LAB_SECTIONS[active]}")
    page.wait_for_function("view => document.querySelector('#dashboard').dataset.activeView === view", arg=active)
    return active
