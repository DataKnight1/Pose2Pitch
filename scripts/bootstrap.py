"""Bootstrap orchestrator used by `RUN_DEFENSIVE_TWIN.bat`: download and/or process the configured matches.

python scripts/bootstrap.py --download --process [--matches ...] [--force]
"""

from __future__ import annotations

import argparse

from common import settings, setup_logging
from download_data import main as download_main
from process_data import main as process_main

LOG = setup_logging("bootstrap")
CFG = settings()


def main() -> None:
    """Parse the options, then run the verified download and/or the processing steps."""
    parser = argparse.ArgumentParser(description="Defensive Twin bootstrap orchestrator")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--matches", nargs="+", type=int, default=CFG["matches"])
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if not args.download and not args.process:
        args.download = args.process = True
    match_args = ["--matches", *[str(v) for v in args.matches]]
    if args.download:
        download_main(match_args)
    if args.process:
        process_args = list(match_args)
        if args.force:
            process_args.append("--force")
        process_main(process_args)


if __name__ == "__main__":
    main()
