"""Bootstrap orchestrator used by `RUN_DEFENSIVE_TWIN.bat`: download, process and materialize the configured matches.

python scripts/pipeline/bootstrap.py [--download] [--process] [--materialize] [--matches ...] [--force]

With no stage flag, all three stages run in order. A failed stage stops the run with
a non-zero exit status.
"""

from __future__ import annotations

import argparse
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import settings, setup_logging
from download_data import main as download_main
from materialize_features import main as materialize_main
from process_data import main as process_main

LOG = setup_logging("bootstrap")
CFG = settings()


def main(argv: list[str] | None = None) -> int:
    """Parse the options, then run the verified download, processing and derived-table stages."""
    parser = argparse.ArgumentParser(description="Defensive Twin bootstrap orchestrator")
    parser.add_argument("--download", action="store_true", help="download and verify the official sources")
    parser.add_argument("--process", action="store_true", help="build the processed store")
    parser.add_argument("--materialize", action="store_true", help="build the versioned derived tables")
    parser.add_argument("--matches", nargs="+", type=int, default=CFG["matches"])
    parser.add_argument("--force", action="store_true", help="rebuild processed matches")
    args = parser.parse_args(argv)
    if not (args.download or args.process or args.materialize):
        args.download = args.process = args.materialize = True
    match_args = ["--matches", *[str(v) for v in args.matches]]
    if args.download:
        status = download_main(match_args)
        if status:
            LOG.error("download or verification failed; not processing unverified data")
            return status
    if args.process:
        process_main([*match_args, "--force"] if args.force else match_args)
    if args.materialize:
        status = materialize_main([arg for match in args.matches for arg in ("--match", str(match))])
        if status:
            LOG.error("derived tables could not be built")
            return status
    return 0


if __name__ == "__main__":
    sys.exit(main())
