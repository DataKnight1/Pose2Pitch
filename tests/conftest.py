"""Test session setup: the regrouped command-line scripts import as top-level modules, as when run directly."""

import sys
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parents[1]
for folder in ("pipeline", "research", "portal", "checks"):
    path: str = str(ROOT / "scripts" / folder)
    if path not in sys.path:
        sys.path.insert(0, path)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
