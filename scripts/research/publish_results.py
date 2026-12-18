"""Write pose2pitch/research/published_results.json from the local experiment records (aggregates only).

Run after `scripts/research/run_pose_evidence.py`, on records produced from a clean commit:

    python scripts/research/publish_results.py [--records outputs/experiments]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.config import ROOT  # noqa: E402
from pose2pitch.research.published import BUNDLE, build_bundle  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Build the bundle and report how many records it holds."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--records", type=Path, default=ROOT / "outputs" / "experiments")
    args: argparse.Namespace = parser.parse_args(argv)
    bundle: dict[str, object] = build_bundle(args.records)
    BUNDLE.write_text(json.dumps(bundle, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    records: object = bundle["records"]
    count: int = len(records) if isinstance(records, dict) else 0
    print(f"[OK] {count} published records -> {BUNDLE.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
