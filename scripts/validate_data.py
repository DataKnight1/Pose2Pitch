from __future__ import annotations

import sys
import argparse
from pathlib import Path

import duckdb

from common import ROOT, settings
from pose_validation import validate_pose_identities

CFG = settings()
DB = ROOT / CFG["database"]


def fail(message: str) -> None:
    print(f"[FAIL] {message}")
    raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=DB)
    args = parser.parse_args()
    if not args.database.exists():
        fail(f"Database does not exist: {args.database}")
    con = duckdb.connect(str(args.database), read_only=True)
    con.execute("SET memory_limit='1GB'")
    con.execute("SET threads=2")
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        required = {"matches", "teams", "players", "tracking_players", "tracking_ball", "pose_metrics", "pose_skeletons", "pose_source_frames"}
        missing = required - tables
        if missing:
            fail(f"Missing tables: {sorted(missing)}")
        matches = con.execute("SELECT match_id, source_kind FROM matches ORDER BY match_id").fetchall()
        if not matches:
            fail("No matches are processed")
        if {m[0] for m in matches} != set(CFG["matches"]):
            fail("The processed database must contain every configured match")
        for match_id, source in matches:
            if source != "skillcorner" or match_id not in CFG["matches"]:
                fail(f"Unsupported fixture {match_id} (source={source}); only configured SkillCorner matches are allowed")
            tracking = con.execute("SELECT COUNT(*) FROM tracking_players WHERE match_id = ?", [match_id]).fetchone()[0]
            balls = con.execute("SELECT COUNT(*) FROM tracking_ball WHERE match_id = ?", [match_id]).fetchone()[0]
            pose = con.execute("SELECT COUNT(*) FROM pose_metrics WHERE match_id = ?", [match_id]).fetchone()[0]
            players = con.execute("SELECT COUNT(*) FROM players WHERE match_id = ?", [match_id]).fetchone()[0]
            skeletons = con.execute("SELECT COUNT(*) FROM pose_skeletons WHERE match_id=?", [match_id]).fetchone()[0]
            source_frames = con.execute("SELECT COUNT(*) FROM pose_source_frames WHERE match_id=?", [match_id]).fetchone()[0]
            if not pose or not skeletons or not source_frames:
                fail(f"Match {match_id} is missing full-resolution pose; rebuild with scripts/process_data.py --poses-only")
            try:
                validate_pose_identities(con, match_id)
            except ValueError as exc:
                fail(str(exc))
            if tracking == 0 or balls == 0 or players == 0:
                fail(f"Match {match_id} missing essential tracking/player rows")
            print(f"[OK] match={match_id} source={source} players={players} tracking={tracking:,} ball={balls:,} pose={pose:,} skeletons={skeletons:,} source_frames={source_frames:,}")
        bad_pose = con.execute("SELECT COUNT(*) FROM pose_metrics WHERE pose_confidence < 0 OR pose_confidence > 100").fetchone()[0]
        if bad_pose:
            fail(f"Found {bad_pose} pose confidence values outside 0..100")
    finally:
        con.close()
    print("[OK] Defensive Twin data validation passed")


if __name__ == "__main__":
    main()
