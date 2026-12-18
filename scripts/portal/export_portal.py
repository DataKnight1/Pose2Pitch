"""Export one configured match to a local, indexed Pose2Pitch package."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT


def moment(value: str) -> tuple:
    """Parse PERIOD:TIMESTAMP_MS:PLAYER_ID[:TARGET_ID] with the original provider identifiers."""
    parts = tuple(map(int, value.split(":")))
    if len(parts) not in (3, 4) or min(parts) < 0:
        raise argparse.ArgumentTypeError("Use PERIOD:TIMESTAMP_MS:PLAYER_ID[:TARGET_ID]")
    return (*parts, None) if len(parts) == 3 else parts


def main() -> None:
    """Export under the ignored processed directory only."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--match", type=int, required=True)
    parser.add_argument("--profile", choices=["full", "highlights"], default="full")
    parser.add_argument(
        "--moment", type=moment, action="append", default=[], help="PERIOD:TIMESTAMP_MS:PLAYER_ID[:TARGET_ID]"
    )
    args = parser.parse_args()
    from pose2pitch.portal.export import export_match
    from pose2pitch.data.services import require_configured_match

    require_configured_match(args.match)
    path: Path = ROOT / "data" / "processed" / f"{args.match}-{args.profile}.p2p"
    export_match(path, args.match, args.profile, args.moment)


if __name__ == "__main__":
    main()
