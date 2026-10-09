from __future__ import annotations

import argparse
import csv
import json
import math
import time
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Iterable

import duckdb
import orjson

from common import ROOT, settings, setup_logging
from app.metrics import pose_features, safe_float
from app.maintenance import remove_synthetic_matches

LOG = setup_logging("bootstrap")
CFG = settings()
DB_PATH = ROOT / CFG["database"]
BATCH_ROWS = int(CFG.get("processing", {}).get("batch_rows", 100000))



def parse_timestamp_ms(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return int(round(v if v > 100000 else v * 1000.0))
    text = str(value).strip()
    try:
        return parse_timestamp_ms(float(text))
    except ValueError:
        pass
    parts = text.split(":")
    try:
        if len(parts) == 3:
            hours, minutes, seconds = float(parts[0]), float(parts[1]), float(parts[2])
            return int(round((hours * 3600 + minutes * 60 + seconds) * 1000))
        if len(parts) == 2:
            minutes, seconds = float(parts[0]), float(parts[1])
            return int(round((minutes * 60 + seconds) * 1000))
        return None
    except ValueError:
        return None


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("PRAGMA threads=4")
    con.execute("SET memory_limit='1GB'")
    con.execute(
        """
    CREATE TABLE IF NOT EXISTS matches (
        match_id BIGINT PRIMARY KEY,
        date_time VARCHAR,
        home_team_id BIGINT,
        home_team_name VARCHAR,
        away_team_id BIGINT,
        away_team_name VARCHAR,
        home_score INTEGER,
        away_score INTEGER,
        pitch_length DOUBLE,
        pitch_width DOUBLE,
        stadium_name VARCHAR,
        source_kind VARCHAR,
        raw_json VARCHAR
    );
    CREATE TABLE IF NOT EXISTS teams (
        match_id BIGINT,
        team_id BIGINT,
        side VARCHAR,
        name VARCHAR,
        short_name VARCHAR,
        acronym VARCHAR,
        jersey_color VARCHAR,
        number_color VARCHAR,
        PRIMARY KEY(match_id, team_id)
    );
    CREATE TABLE IF NOT EXISTS players (
        match_id BIGINT,
        player_id BIGINT,
        team_id BIGINT,
        number INTEGER,
        first_name VARCHAR,
        last_name VARCHAR,
        short_name VARCHAR,
        position_name VARCHAR,
        position_group VARCHAR,
        trackable_object BIGINT,
        PRIMARY KEY(match_id, player_id)
    );
    CREATE TABLE IF NOT EXISTS tracking_players (
        match_id BIGINT,
        frame BIGINT,
        timestamp_ms BIGINT,
        period INTEGER,
        player_id BIGINT,
        x DOUBLE,
        y DOUBLE,
        is_detected BOOLEAN
    );
    CREATE TABLE IF NOT EXISTS tracking_ball (
        match_id BIGINT,
        frame BIGINT,
        timestamp_ms BIGINT,
        period INTEGER,
        x DOUBLE,
        y DOUBLE,
        z DOUBLE,
        is_detected BOOLEAN,
        possession_player_id BIGINT,
        possession_group VARCHAR
    );
    CREATE TABLE IF NOT EXISTS pose_metrics (
        match_id BIGINT,
        pose_frame BIGINT,
        timestamp_ms BIGINT,
        period INTEGER,
        player_id BIGINT,
        x DOUBLE,
        y DOUBLE,
        body_axis_deg DOUBLE,
        left_knee_deg DOUBLE,
        right_knee_deg DOUBLE,
        left_hip_deg DOUBLE,
        right_hip_deg DOUBLE,
        trunk_lean_deg DOUBLE,
        stance_width_m DOUBLE,
        avg_error_cm DOUBLE,
        pose_confidence DOUBLE
    );
    CREATE TABLE IF NOT EXISTS pose_skeletons (
        match_id BIGINT,
        pose_frame BIGINT,
        timestamp_ms BIGINT,
        period INTEGER,
        player_id BIGINT,
        joints_json VARCHAR
    );
    CREATE TABLE IF NOT EXISTS pose_source_frames (
        match_id BIGINT,
        source_member VARCHAR,
        source_line BIGINT,
        raw_json VARCHAR,
        PRIMARY KEY(match_id, source_member, source_line)
    );
    CREATE TABLE IF NOT EXISTS dynamic_events (
        match_id BIGINT,
        row_number BIGINT,
        timestamp_ms BIGINT,
        frame BIGINT,
        event_type VARCHAR,
        player_id BIGINT,
        team_id BIGINT,
        pressure VARCHAR,
        time_to_impact VARCHAR,
        passing_option_ease VARCHAR,
        epv_total DOUBLE,
        raw_json VARCHAR
    );
    CREATE TABLE IF NOT EXISTS phases_of_play (
        match_id BIGINT,
        row_number BIGINT,
        start_timestamp_ms BIGINT,
        end_timestamp_ms BIGINT,
        start_frame BIGINT,
        end_frame BIGINT,
        in_possession_phase VARCHAR,
        out_of_possession_phase VARCHAR,
        raw_json VARCHAR
    );
    CREATE TABLE IF NOT EXISTS processing_runs (
        run_id VARCHAR,
        match_id BIGINT,
        started_unix BIGINT,
        finished_unix BIGINT,
        status VARCHAR,
        tracking_rows BIGINT,
        pose_rows BIGINT,
        skeleton_rows BIGINT,
        event_rows BIGINT,
        phase_rows BIGINT,
        notes VARCHAR
    );
    """
    )
    for table in ("pose_skeletons", "pose_metrics"):
        con.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS source_observation BIGINT")


def create_indexes(con: duckdb.DuckDBPyConnection) -> None:
    LOG.info("verifying / building database secondary indexes...")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tracking_match_time ON tracking_players(match_id, timestamp_ms)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tracking_player_time ON tracking_players(match_id, player_id, timestamp_ms)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_ball_match_time ON tracking_ball(match_id, timestamp_ms)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_pose_player_time ON pose_metrics(match_id, player_id, timestamp_ms)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_skeleton_player_time ON pose_skeletons(match_id, player_id, timestamp_ms)")
    LOG.info("secondary indexes ready")


def _int_or_none(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None


def delete_match(con: duckdb.DuckDBPyConnection, match_id: int) -> None:
    tables = [
        "matches",
        "teams",
        "players",
        "tracking_players",
        "tracking_ball",
        "pose_metrics",
        "pose_skeletons",
        "pose_source_frames",
        "dynamic_events",
        "phases_of_play",
    ]
    for table in tables:
        con.execute(f"DELETE FROM {table} WHERE match_id = ?", [match_id])


def ingest_match_metadata(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> None:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    home = data.get("home_team") or {}
    away = data.get("away_team") or {}
    home_kit = data.get("home_team_kit") or {}
    away_kit = data.get("away_team_kit") or {}
    stadium = data.get("stadium") or {}
    pitch_length = safe_float(data.get("pitch_length"))
    pitch_width = safe_float(data.get("pitch_width"))
    con.execute(
        "INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            match_id,
            data.get("date_time"),
            home.get("id"),
            home.get("name") or home.get("short_name"),
            away.get("id"),
            away.get("name") or away.get("short_name"),
            data.get("home_team_score"),
            data.get("away_team_score"),
            pitch_length,
            pitch_width,
            stadium.get("name"),
            "skillcorner",
            json.dumps(data),
        ],
    )
    con.executemany(
        "INSERT INTO teams VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [
                match_id,
                home.get("id"),
                "home",
                home.get("name"),
                home.get("short_name"),
                home.get("acronym"),
                home_kit.get("jersey_color"),
                home_kit.get("number_color"),
            ],
            [
                match_id,
                away.get("id"),
                "away",
                away.get("name"),
                away.get("short_name"),
                away.get("acronym"),
                away_kit.get("jersey_color"),
                away_kit.get("number_color"),
            ],
        ],
    )
    rows = []
    for p in data.get("players", []):
        role = p.get("player_role") or {}
        short_name = (
            p.get("short_name")
            or f"{p.get('first_name', '')} {p.get('last_name', '')}".strip()
        )
        rows.append([
            match_id,
            p.get("id"),
            p.get("team_id"),
            p.get("number"),
            p.get("first_name"),
            p.get("last_name"),
            short_name,
            role.get("name"),
            role.get("position_group"),
            p.get("trackable_object"),
        ])
    if rows:
        con.executemany(
            "INSERT INTO players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
        )


def flush(con: duckdb.DuckDBPyConnection, sql: str, batch: list[Any]) -> int:
    if not batch:
        return 0
    con.executemany(sql, batch)
    n = len(batch)
    batch.clear()
    return n


def ingest_tracking(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> tuple[int, int]:
    LOG.info("processing tracking %s", path.name)
    file_str = str(path).replace("\\", "/")

    # High-performance bulk ingestion via DuckDB's native multithreaded JSON engine
    t0 = time.time()
    con.execute(
        f"""
        INSERT INTO tracking_ball
        SELECT
            {match_id} AS match_id,
            frame,
            COALESCE(
                CAST(ROUND(epoch(timestamp) * 1000) AS BIGINT),
                frame * 100
            ) AS timestamp_ms,
            CAST(period AS INTEGER) AS period,
            ball_data.x AS x,
            ball_data.y AS y,
            ball_data.z AS z,
            ball_data.is_detected AS is_detected,
            possession.player_id AS possession_player_id,
            possession."group" AS possession_group
        FROM read_ndjson('{file_str}')
        """
    )
    con.execute(
        f"""
        INSERT INTO tracking_players
        SELECT
            {match_id} AS match_id,
            frame,
            COALESCE(
                CAST(ROUND(epoch(timestamp) * 1000) AS BIGINT),
                frame * 100
            ) AS timestamp_ms,
            CAST(period AS INTEGER) AS period,
            p.player_id AS player_id,
            p.x AS x,
            p.y AS y,
            p.is_detected AS is_detected
        FROM (
            SELECT frame, timestamp, period, UNNEST(player_data) AS p
            FROM read_ndjson('{file_str}')
        )
        """
    )
    player_count = con.execute("SELECT COUNT(*) FROM tracking_players WHERE match_id = ?", [match_id]).fetchone()[0]
    ball_count = con.execute("SELECT COUNT(*) FROM tracking_ball WHERE match_id = ?", [match_id]).fetchone()[0]
    LOG.info(
        "  tracking ingested in %.2fs: %s players, %s ball frames",
        time.time() - t0,
        f"{player_count:,}",
        f"{ball_count:,}",
    )
    return player_count, ball_count


def _fmt(val: float | None, digits: int = 2) -> str:
    return f"{val:.{digits}f}" if val is not None else "\\N"


def iter_pose_source(archive: Path):
    """Yield every JSONL record with exact source text and deterministic lineage."""
    with zipfile.ZipFile(archive) as zf:
        members = sorted(info.filename for info in zf.infolist()
                         if not info.is_dir() and info.filename.endswith(".jsonl")
                         and not info.filename.startswith("__MACOSX/"))
        if not members:
            raise ValueError(f"No .jsonl member found in {archive}")
        if len(set(members)) != len(members):
            raise ValueError(f"Duplicate JSONL member names in {archive}")
        for member in members:
            with zf.open(member) as fh:
                for line_no, line in enumerate(fh, 1):
                    if not line.strip():
                        continue
                    try:
                        raw = line.decode("utf-8")
                        record = orjson.loads(line)
                        if not isinstance(record, dict):
                            raise ValueError("Expected a frame object")
                        players = record.get("player_data")
                        if players is None:
                            players = record.get("players", [])
                        if players is None:
                            players = []
                        if not isinstance(players, list) or any(not isinstance(p, dict) for p in players):
                            raise ValueError("Expected a list of player objects")
                    except (ValueError, UnicodeError) as exc:
                        raise ValueError(f"{archive.name}:{member}:line {line_no}: {exc}") from exc
                    yield member, line_no, raw, record, players


def ingest_pose(con: duckdb.DuckDBPyConnection, match_id: int, archive: Path) -> tuple[int, int]:
    LOG.info("processing full-resolution body pose %s", archive.name)
    t0 = time.time()
    cache = ROOT / "data" / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    metric_count = skeleton_count = source_count = 0
    with tempfile.TemporaryDirectory(prefix=f"pose_{match_id}_", dir=cache) as folder:
        paths = [Path(folder) / f"{name}.tsv" for name in ("metrics", "skeletons", "source")]
        with paths[0].open("w", encoding="utf-8", newline="", buffering=1024*1024) as metrics, \
             paths[1].open("w", encoding="utf-8", newline="", buffering=1024*1024) as skeletons, \
             paths[2].open("w", encoding="utf-8", newline="", buffering=1024*1024) as sources:
            metric_writer, skeleton_writer, source_writer = [
                csv.writer(fh, delimiter="\t", lineterminator="\n") for fh in (metrics, skeletons, sources)]
            for member, line_no, raw, record, players in iter_pose_source(archive):
                source_writer.writerow([match_id, member, line_no, raw])
                source_count += 1
                frame = _int_or_none(record.get("frame"))
                timestamp = parse_timestamp_ms(record.get("timestamp"))
                if timestamp is None and frame is not None:
                    timestamp = frame * 40
                period = _int_or_none(record.get("period"))
                for player in players:
                    joints = player.get("joints")
                    identity = [match_id, frame, timestamp, period, _int_or_none(player.get("player_id"))]
                    normalized_identity = ["\\N" if value is None else value for value in identity]
                    if isinstance(joints, dict) and joints:
                        features = pose_features(joints)
                        metric_writer.writerow(normalized_identity + [
                            _fmt(safe_float(player.get("x")), 4), _fmt(safe_float(player.get("y")), 4),
                            *[_fmt(features[name], 4 if name == "stance_width_m" else 2) for name in (
                                "body_axis_deg", "left_knee_deg", "right_knee_deg", "left_hip_deg",
                                "right_hip_deg", "trunk_lean_deg", "stance_width_m", "avg_error_cm", "pose_confidence")],
                            skeleton_count + 1])
                        metric_count += 1
                    # Retain provider objects, precision, nulls and per-joint uncertainty.
                    skeleton_writer.writerow(normalized_identity + [json.dumps(joints, separators=(",", ":"), ensure_ascii=False), skeleton_count + 1])
                    skeleton_count += 1
                if source_count % 25000 == 0:
                    LOG.info("  source frames=%s player observations=%s (%.1fs)",
                             f"{source_count:,}", f"{metric_count:,}", time.time()-t0)
        for table, path, count in zip(("pose_metrics", "pose_skeletons", "pose_source_frames"),
                                     paths, (metric_count, skeleton_count, source_count)):
            if count:
                escaped = path.as_posix().replace("'", "''")
                con.execute(f"""COPY {table} FROM '{escaped}'
                    (DELIMITER E'\\t', HEADER FALSE, NULL '\\N', QUOTE '"', ESCAPE '"',
                     AUTO_DETECT FALSE, NEW_LINE '\\n')""")
    LOG.info("full-resolution pose complete in %.1fs: %s source frames, %s poses, %s skeletons",
             time.time()-t0, f"{source_count:,}", f"{metric_count:,}", f"{skeleton_count:,}")
    return metric_count, skeleton_count


def rebuild_pose(con: duckdb.DuckDBPyConnection, match_id: int) -> None:
    archive = ROOT / "data" / "raw" / str(match_id) / f"{match_id}_bodypose.jsonl.zip"
    if not archive.is_file():
        raise FileNotFoundError(archive)
    if not con.execute("SELECT COUNT(*) FROM matches WHERE match_id=?", [match_id]).fetchone()[0]:
        raise ValueError(f"Match {match_id} must be fully processed before rebuilding pose")
    con.execute("BEGIN TRANSACTION")
    try:
        for table in ("pose_metrics", "pose_skeletons", "pose_source_frames"):
            con.execute(f"DELETE FROM {table} WHERE match_id=?", [match_id])
        started = int(time.time())
        metrics, skeletons = ingest_pose(con, match_id, archive)
        con.execute("INSERT INTO processing_runs VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
            f"pose_full_v2_{match_id}_{time.time_ns()}", match_id, started, int(time.time()),
            "success", 0, metrics, skeletons, 0, 0, "pose_retention_v2; all source frames and player observations"])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def first_present(row: dict[str, Any], keys: Iterable[str]) -> Any | None:
    lower = {k.lower(): k for k in row}
    for key in keys:
        actual = lower.get(key.lower())
        if actual and row[actual] not in (None, ""):
            return row[actual]
    return None


def ingest_events(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> int:
    frame_to_time = {
        int(f): int(t)
        for f, t in con.execute(
            "SELECT frame, timestamp_ms FROM tracking_ball WHERE match_id = ? AND frame IS NOT NULL AND timestamp_ms IS NOT NULL",
            [match_id],
        ).fetchall()
    }
    rows = []
    count = 0
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, 1):
            frame = _int_or_none(first_present(row, ["frame", "start_frame", "frame_start", "event_frame", "possession_start_frame"]))
            ts = parse_timestamp_ms(first_present(row, ["timestamp", "start_timestamp", "event_timestamp", "start_time", "time", "possession_start_time"]))
            if ts is None and frame is not None:
                ts = frame_to_time.get(frame, frame * 100)
            event_type = first_present(row, ["event_type", "event", "type", "event_name", "event_type_name", "subtype", "category"])
            player_id = _int_or_none(first_present(row, ["player_id", "possession_player_id", "receiver_player_id"]))
            team_id = _int_or_none(first_present(row, ["team_id", "possession_team_id"]))
            pressure = first_present(row, ["overall_pressure_start", "overall_pressure_end", "pressure"])
            tti = first_present(row, ["time_to_impact_start", "time_to_impact_end", "time_to_impact"])
            passing = first_present(row, ["passing_option_ease_start", "passing_option_ease_end", "passing_option_ease"])
            epv = safe_float(first_present(row, ["possession_epv_total", "pass_epv_total", "epv_total"]))
            rows.append([
                match_id,
                idx,
                ts,
                frame,
                event_type,
                player_id,
                team_id,
                pressure,
                tti,
                passing,
                epv,
                json.dumps(row, separators=(",", ":")),
            ])
            if len(rows) >= BATCH_ROWS:
                count += flush(con, "INSERT INTO dynamic_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    count += flush(con, "INSERT INTO dynamic_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return count


def count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return max(0, sum(1 for _ in fh) - 1)


def ingest_phases(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> int:
    frame_to_time = {
        int(f): int(t)
        for f, t in con.execute(
            "SELECT frame, timestamp_ms FROM tracking_ball WHERE match_id = ? AND frame IS NOT NULL AND timestamp_ms IS NOT NULL",
            [match_id],
        ).fetchall()
    }
    rows = []
    count = 0
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, 1):
            sf = _int_or_none(first_present(row, ["start_frame", "frame_start", "start"]))
            ef = _int_or_none(first_present(row, ["end_frame", "frame_end", "end"]))
            sts = parse_timestamp_ms(first_present(row, ["start_timestamp", "start_time", "timestamp_start"]))
            ets = parse_timestamp_ms(first_present(row, ["end_timestamp", "end_time", "timestamp_end"]))
            if sts is None and sf is not None:
                sts = frame_to_time.get(sf, sf * 100)
            if ets is None and ef is not None:
                ets = frame_to_time.get(ef, ef * 100)
            inp = first_present(row, ["in_possession_phase", "in_possession", "attacking_phase", "phase_in_possession"])
            oop = first_present(row, ["out_of_possession_phase", "out_of_possession", "defending_phase", "phase_out_of_possession"])
            rows.append([
                match_id,
                idx,
                sts,
                ets,
                sf,
                ef,
                inp,
                oop,
                json.dumps(row, separators=(",", ":")),
            ])
            if len(rows) >= BATCH_ROWS:
                count += flush(con, "INSERT INTO phases_of_play VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    count += flush(con, "INSERT INTO phases_of_play VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return count


def process_match(con: duckdb.DuckDBPyConnection, match_id: int, force: bool = False) -> None:
    raw = ROOT / "data" / "raw" / str(match_id)
    required = {
        "match": raw / f"{match_id}_match.json",
        "tracking": raw / f"{match_id}_tracking_extrapolated.jsonl",
        "dynamic_events": raw / f"{match_id}_dynamic_events.csv",
        "phases_of_play": raw / f"{match_id}_phases_of_play.csv",
        "pose": raw / f"{match_id}_bodypose.jsonl.zip",
    }
    missing = [name for name, p in required.items() if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Match {match_id} is missing raw files: {missing}. Run scripts/download_data.py first.")

    exists = con.execute("SELECT COUNT(*) FROM matches WHERE match_id = ?", [match_id]).fetchone()[0] > 0
    if exists and not force:
        LOG.info("match %s already processed; use --force to rebuild", match_id)
        return

    run_id = f"proc_{match_id}_{int(time.time())}"
    started = int(time.time())
    con.execute("BEGIN TRANSACTION")
    try:
        if exists:
            delete_match(con, match_id)
        ingest_match_metadata(con, match_id, required["match"])
        tracking_rows, ball_rows = ingest_tracking(con, match_id, required["tracking"])
        pose_rows, skeleton_rows = ingest_pose(con, match_id, required["pose"])
        ingest_events(con, match_id, required["dynamic_events"])
        event_rows = con.execute("SELECT COUNT(*) FROM dynamic_events WHERE match_id = ?", [match_id]).fetchone()[0]
        phase_rows = ingest_phases(con, match_id, required["phases_of_play"])
        con.execute(
            "INSERT INTO processing_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                run_id,
                match_id,
                started,
                int(time.time()),
                "success",
                tracking_rows,
                pose_rows,
                skeleton_rows,
                event_rows,
                phase_rows,
                f"ball_rows={ball_rows}",
            ],
        )
        con.execute("COMMIT")
        LOG.info(
            "processed %s: tracking players=%s pose=%s skeletons=%s events=%s phases=%s",
            match_id,
            f"{tracking_rows:,}",
            f"{pose_rows:,}",
            f"{skeleton_rows:,}",
            f"{event_rows:,}",
            f"{phase_rows:,}",
        )
    except Exception as exc:
        con.execute("ROLLBACK")
        con.execute(
            "INSERT INTO processing_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                run_id,
                match_id,
                started,
                int(time.time()),
                "failed",
                0,
                0,
                0,
                0,
                0,
                str(exc)[:1000],
            ],
        )
        raise


def main(argv: Iterable[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Process official SkillCorner data into the Defensive Twin DuckDB store.")
    parser.add_argument("--matches", nargs="+", type=int, default=CFG["matches"])
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--poses-only", action="store_true", help="Transactionally rebuild full-resolution pose only")
    parser.add_argument("--database", type=Path, default=DB_PATH, help="Target processed database")
    args = parser.parse_args(argv)

    args.database.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.database))
    try:
        init_schema(con)
        removed = remove_synthetic_matches(con)
        if removed:
            LOG.info("Removed synthetic fixtures: %s", removed)
        for match_id in args.matches:
            LOG.info("=== processing match %s ===", match_id)
            if args.poses_only:
                rebuild_pose(con, match_id)
            else:
                process_match(con, match_id, force=args.force)
        create_indexes(con)
        con.execute("ANALYZE")
    finally:
        con.close()
    LOG.info("database ready: %s", args.database)
    if args.poses_only:
        return
    from prepare_assets import prepare_assets
    asset_report = prepare_assets()
    if asset_report["errors"]:
        raise ValueError("Local asset mapping errors: " + "; ".join(asset_report["errors"]))
    LOG.info("Prepared %s player photos and %s club logos",
             sum(p["status"] == "matched" for p in asset_report["players"]),
             sum(t["status"] == "matched" for t in asset_report["teams"]))


if __name__ == "__main__":
    main()
