"""Reconcile full pose storage with immutable archives, using bounded memory."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Iterator, Sequence

import duckdb

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings
from process_data import iter_pose_source, parse_timestamp_ms, _int_or_none
from pose2pitch.data.pose_validation import validate_pose_identities


def record_hash(identity: Sequence[Any], joints: Any) -> int:
    """Order-independent hash contribution of one pose entry (identity plus joints, canonical JSON)."""
    canonical = json.dumps(
        [*identity, joints], sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return int.from_bytes(hashlib.sha256(canonical).digest(), "big")


def batches(cursor: duckdb.DuckDBPyConnection, size: int = 1000) -> Iterator[tuple[Any, ...]]:
    """Iterate over a cursor's rows, fetching `size` at a time."""
    while rows := cursor.fetchmany(size):
        yield from rows


def source_rows_in_order(
    con: duckdb.DuckDBPyConnection, match_id: int, page_size: int = 512
) -> Iterator[tuple[Any, ...]]:
    """Stored source frames of a match in archive order, read in bounded pages."""
    # Sort small lineage keys, then read bounded payload ranges, not gigabytes of JSON.
    keys = con.execute(
        """
        SELECT source_member,source_line FROM pose_source_frames
        WHERE match_id=? ORDER BY source_member,source_line
    """,
        [match_id],
    ).fetchall()
    start = 0
    while start < len(keys):
        member, first_line = keys[start]
        end = start + 1
        while end < len(keys) and end - start < page_size and keys[end][0] == member:
            end += 1
        yield from con.execute(
            """
            SELECT source_member,source_line,raw_json FROM pose_source_frames
            WHERE match_id=? AND source_member=? AND source_line BETWEEN ? AND ?
            ORDER BY source_line
        """,
            [match_id, member, first_line, keys[end - 1][1]],
        ).fetchall()
        start = end


def audit_match(con: duckdb.DuckDBPyConnection, match_id: int, archive: Path) -> dict[str, Any]:
    """Reconcile the store with the immutable archive: counts, identities and payload hash multiset."""
    validate_pose_identities(con, match_id)
    modulus = 1 << 256
    expected_hash = actual_hash = 0
    frames = players_count = eligible = 0
    reader = con.cursor()
    source_rows = iter(source_rows_in_order(reader, match_id))
    try:
        for member, line, raw, record, players in iter_pose_source(archive):
            stored = next(source_rows, None)
            if stored != (member, line, raw):
                raise ValueError(f"{match_id}: source mismatch at {member}:{line}")
            frames += 1
            frame = _int_or_none(record.get("frame"))
            timestamp = parse_timestamp_ms(record.get("timestamp"))
            period = _int_or_none(record.get("period"))
            for player in players:
                joints = player.get("joints")
                players_count += 1
                eligible += bool(isinstance(joints, dict) and joints)
                identity = [match_id, frame, timestamp, period, _int_or_none(player.get("player_id")), players_count]
                expected_hash = (expected_hash + record_hash(identity, joints)) % modulus
        if next(source_rows, None) is not None:
            raise ValueError(f"{match_id}: unexpected additional stored source frame")
    finally:
        reader.close()
    actual_count = 0
    for row in batches(
        con.execute(
            (
                "SELECT match_id,pose_frame,timestamp_ms,period,player_id,source_observation,joints_json FROM "
                "pose_skeletons WHERE match_id=?"
            ),
            [match_id],
        )
    ):
        actual_count += 1
        actual_hash = (actual_hash + record_hash(row[:6], json.loads(row[6]))) % modulus
    if actual_count != players_count or actual_hash != expected_hash:
        raise ValueError(
            f"{match_id}: source/skeleton payload mismatch ({players_count} source entries, {actual_count} stored)"
        )
    metrics = con.execute("SELECT COUNT(*) FROM pose_metrics WHERE match_id=?", [match_id]).fetchone()[0]
    if metrics != eligible:
        raise ValueError(f"{match_id}: expected {eligible} derived metric rows, found {metrics}")
    with archive.open("rb") as fh:
        archive_hash = hashlib.file_digest(fh, "sha256").hexdigest()
    return {
        "match_id": match_id,
        "source_frames": frames,
        "source_player_entries": players_count,
        "skeleton_rows": actual_count,
        "metric_rows": metrics,
        "archive_sha256": archive_hash,
        "skeleton_multiset_sha256_sum": f"{actual_hash:064x}",
        "skeleton_hash_version": "stdlib-json-v1",
        "source_text_exact": True,
        "status": "passed",
        "retention_version": 2,
    }


def main() -> None:
    """Command-line entry point: audit every match with a full archive and write the report."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=ROOT / settings()["database"])
    parser.add_argument("--report", type=Path, default=ROOT / "outputs" / "audit" / "pose_retention_audit.json")
    args = parser.parse_args()
    results = []
    with duckdb.connect(str(args.database), read_only=True) as con:
        con.execute("SET memory_limit='1GB'")
        con.execute("SET threads=2")
        for match_id in settings()["matches"]:
            print(f"Auditing every source pose for {match_id}...", flush=True)
            results.append(
                audit_match(con, match_id, ROOT / "data" / "raw" / str(match_id) / f"{match_id}_bodypose.jsonl.zip")
            )
            print(json.dumps(results[-1]), flush=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"database": str(args.database), "matches": results}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
