"""Process the official SkillCorner files of the configured matches into the DuckDB store (docs/data.md).

    python scripts/pipeline/process_data.py [--matches ...] [--force] [--poses-only]
                                   [--pose-source archive|sample|none] [--database PATH]

Raw files are only read. Each match is ingested in one transaction with lineage
(`source_files`, `processing_runs`); missing values stay null.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import time
import tempfile
import zipfile
from pathlib import Path
from typing import IO, Any, Iterable, Iterator

import duckdb

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings, setup_logging
from pose2pitch.body.metrics import pose_features, safe_float
from pose2pitch.data import derived_store
from pose2pitch.data.maintenance import remove_synthetic_matches

LOG = setup_logging("bootstrap")
CFG = settings()
DB_PATH = ROOT / CFG["database"]
BATCH_ROWS = int(CFG.get("processing", {}).get("batch_rows", 100000))


def parse_timestamp_ms(value: Any) -> int | None:
    """Milliseconds from a SkillCorner time (`HH:MM:SS.ff`, `MM:SS`, seconds or ms); `None` if empty or invalid."""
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
    """Create the store tables (store contract v2) if they do not exist, and set DuckDB resource limits."""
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
    # Store contract v2 (06_DATA_CONTRACTS.md): period-aware event/phase keys and lineage.
    for table, column, kind in (
        ("matches", "home_team_side", "VARCHAR"),
        ("dynamic_events", "event_id", "VARCHAR"),
        ("dynamic_events", "period", "INTEGER"),
        ("dynamic_events", "frame_end", "BIGINT"),
        ("dynamic_events", "end_timestamp_ms", "BIGINT"),
        ("dynamic_events", "event_subtype", "VARCHAR"),
        ("dynamic_events", "attacking_side", "VARCHAR"),
        ("phases_of_play", "period", "INTEGER"),
        ("phases_of_play", "phase_index", "BIGINT"),
        ("phases_of_play", "team_in_possession_id", "BIGINT"),
        ("phases_of_play", "attacking_side", "VARCHAR"),
    ):
        con.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}")
    con.execute("""
    CREATE TABLE IF NOT EXISTS source_files (
        match_id BIGINT,
        role VARCHAR,
        file_name VARCHAR,
        bytes BIGINT,
        sha256 VARCHAR,
        upstream_revision VARCHAR,
        verified_against VARCHAR,
        recorded_unix BIGINT,
        PRIMARY KEY(match_id, role)
    )""")


SECONDARY_INDEXES = (
    "idx_tracking_match_time",
    "idx_tracking_player_time",
    "idx_ball_match_time",
    "idx_pose_player_time",
    "idx_skeleton_player_time",
)


def drop_indexes(con: duckdb.DuckDBPyConnection) -> None:
    """Drop the secondary indexes before a rebuild.

    DuckDB 1.3.2 can abort (InternalException, NULL shared_ptr) when a transaction
    deletes and re-inserts indexed rows; rebuilds therefore run without the secondary
    ART indexes, which `create_indexes` restores at the end of every run.
    """
    for name in SECONDARY_INDEXES:
        con.execute(f"DROP INDEX IF EXISTS {name}")


def create_indexes(con: duckdb.DuckDBPyConnection) -> None:
    """Create the secondary indexes used by the time-window queries (idempotent)."""
    LOG.info("verifying / building database secondary indexes...")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tracking_match_time ON tracking_players(match_id, timestamp_ms)")
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_tracking_player_time ON tracking_players(match_id, player_id, timestamp_ms)"
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_ball_match_time ON tracking_ball(match_id, timestamp_ms)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_pose_player_time ON pose_metrics(match_id, player_id, timestamp_ms)")
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_skeleton_player_time ON pose_skeletons(match_id, player_id, timestamp_ms)"
    )
    LOG.info("secondary indexes ready")


def _int_or_none(v: Any) -> int | None:
    """Integer value of a cell (accepts `12.0`), or `None` if empty or not numeric."""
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
    """Delete every row of a match from all store tables (before a forced re-ingest)."""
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
        "source_files",
    ]
    for table in tables:
        con.execute(f"DELETE FROM {table} WHERE match_id = ?", [match_id])
    derived_store.drop_match(con, match_id)


def ingest_match_metadata(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> None:
    """Ingest the match JSON: match, teams (with kit colours) and players."""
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
        """INSERT INTO matches (match_id, date_time, home_team_id, home_team_name, away_team_id,
               away_team_name, home_score, away_score, pitch_length, pitch_width, stadium_name,
               source_kind, raw_json, home_team_side)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
            json.dumps(data.get("home_team_side")) if data.get("home_team_side") is not None else None,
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
        short_name = p.get("short_name") or f"{p.get('first_name', '')} {p.get('last_name', '')}".strip()
        rows.append(
            [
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
            ]
        )
    if rows:
        con.executemany("INSERT INTO players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def flush(con: duckdb.DuckDBPyConnection, sql: str, batch: list[Any]) -> int:
    """Insert a batch of rows with `executemany`, clear it and return how many were written."""
    if not batch:
        return 0
    con.executemany(sql, batch)
    n = len(batch)
    batch.clear()
    return n


def ingest_tracking(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> tuple[int, int]:
    """Ingest tracking JSONL with DuckDB's JSON reader: player rows and ball rows, keyed by (period, time).

    Returns `(player_rows, ball_rows)`.
    """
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
            CAST(ROUND(epoch(timestamp) * 1000) AS BIGINT) AS timestamp_ms,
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
            CAST(ROUND(epoch(timestamp) * 1000) AS BIGINT) AS timestamp_ms,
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
    r"""Format a number for the TSV staging files, with `\N` for null."""
    return f"{val:.{digits}f}" if val is not None else "\\N"


def _pose_member_streams(archive: Path) -> Iterator[tuple[str, IO[bytes]]]:
    """Yield `(member_name, binary_stream)` for a pose zip archive or a single .jsonl.gz.

    The official repository sample (`sample_<match>_phase<n>.jsonl.gz`) is a gzip of one
    JSONL member; the Hugging Face match archives are zips of JSONL members.
    """
    if archive.name.endswith(".gz"):
        with gzip.open(archive, "rb") as fh:
            yield archive.name[:-3], fh
        return
    with zipfile.ZipFile(archive) as zf:
        members = sorted(
            info.filename
            for info in zf.infolist()
            if not info.is_dir() and info.filename.endswith(".jsonl") and not info.filename.startswith("__MACOSX/")
        )
        if not members:
            raise ValueError(f"No .jsonl member found in {archive}")
        if len(set(members)) != len(members):
            raise ValueError(f"Duplicate JSONL member names in {archive}")
        for member in members:
            with zf.open(member) as fh:
                yield member, fh


def _strict_pose_constant(_value: str) -> float:
    """Reject non-standard JSON constants in official pose records."""
    raise ValueError("Non-finite number in pose JSON")


def _strict_pose_float(value: str) -> float:
    """Reject floating-point overflow rather than persisting infinity."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite number in pose JSON")
    return number


def iter_pose_source(archive: Path) -> Iterator[tuple[str, int, str, dict[str, Any], list[dict[str, Any]]]]:
    """Yield every JSONL record with exact source text and deterministic lineage."""
    for member, fh in _pose_member_streams(archive):
        for line_no, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                raw = line.decode("utf-8")
                record = json.loads(raw, parse_constant=_strict_pose_constant, parse_float=_strict_pose_float)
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
    """Stream a full-resolution pose archive into the store via TSV staging files in `data/cache/`.

    Every source frame and player entry is retained, including null joints and per-joint
    uncertainty (retention v2). Returns `(metric_rows, skeleton_rows)`.
    """
    LOG.info("processing full-resolution body pose %s", archive.name)
    t0 = time.time()
    cache = ROOT / "data" / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    metric_count = skeleton_count = source_count = 0
    with tempfile.TemporaryDirectory(prefix=f"pose_{match_id}_", dir=cache) as folder:
        paths = [Path(folder) / f"{name}.tsv" for name in ("metrics", "skeletons", "source")]
        with (
            paths[0].open("w", encoding="utf-8", newline="", buffering=1024 * 1024) as metrics,
            paths[1].open("w", encoding="utf-8", newline="", buffering=1024 * 1024) as skeletons,
            paths[2].open("w", encoding="utf-8", newline="", buffering=1024 * 1024) as sources,
        ):
            metric_writer, skeleton_writer, source_writer = [
                csv.writer(fh, delimiter="\t", lineterminator="\n") for fh in (metrics, skeletons, sources)
            ]
            for member, line_no, raw, record, players in iter_pose_source(archive):
                source_writer.writerow([match_id, member, line_no, raw])
                source_count += 1
                frame = _int_or_none(record.get("frame"))
                # Null source time stays null: frame*40 is not the match clock.
                timestamp = parse_timestamp_ms(record.get("timestamp"))
                period = _int_or_none(record.get("period"))
                for player in players:
                    joints = player.get("joints")
                    identity = [match_id, frame, timestamp, period, _int_or_none(player.get("player_id"))]
                    normalized_identity = ["\\N" if value is None else value for value in identity]
                    if isinstance(joints, dict) and joints:
                        features = pose_features(joints)
                        metric_writer.writerow(
                            normalized_identity
                            + [
                                _fmt(safe_float(player.get("x")), 4),
                                _fmt(safe_float(player.get("y")), 4),
                                *[
                                    _fmt(features[name], 4 if name == "stance_width_m" else 2)
                                    for name in (
                                        "body_axis_deg",
                                        "left_knee_deg",
                                        "right_knee_deg",
                                        "left_hip_deg",
                                        "right_hip_deg",
                                        "trunk_lean_deg",
                                        "stance_width_m",
                                        "avg_error_cm",
                                        "pose_confidence",
                                    )
                                ],
                                skeleton_count + 1,
                            ]
                        )
                        metric_count += 1
                    # Retain provider objects, precision, nulls and per-joint uncertainty.
                    skeleton_writer.writerow(
                        normalized_identity
                        + [json.dumps(joints, separators=(",", ":"), ensure_ascii=False), skeleton_count + 1]
                    )
                    skeleton_count += 1
                if source_count % 25000 == 0:
                    LOG.info(
                        "  source frames=%s player observations=%s (%.1fs)",
                        f"{source_count:,}",
                        f"{metric_count:,}",
                        time.time() - t0,
                    )
        for table, path, count in zip(
            ("pose_metrics", "pose_skeletons", "pose_source_frames"),
            paths,
            (metric_count, skeleton_count, source_count),
        ):
            if count:
                escaped = path.as_posix().replace("'", "''")
                con.execute(f"""COPY {table} FROM '{escaped}'
                    (DELIMITER E'\\t', HEADER FALSE, NULL '\\N', QUOTE '"', ESCAPE '"',
                     AUTO_DETECT FALSE, NEW_LINE '\\n')""")
    LOG.info(
        "full-resolution pose complete in %.1fs: %s source frames, %s poses, %s skeletons",
        time.time() - t0,
        f"{source_count:,}",
        f"{metric_count:,}",
        f"{skeleton_count:,}",
    )
    return metric_count, skeleton_count


def rebuild_pose(con: duckdb.DuckDBPyConnection, match_id: int) -> None:
    """Transactionally replace a processed match's pose tables from its full archive (`--poses-only`).

    Raises:
        FileNotFoundError: if the archive is missing.
        ValueError: if the match has not been fully processed first.
    """
    archive = ROOT / "data" / "raw" / str(match_id) / f"{match_id}_bodypose.jsonl.zip"
    if not archive.is_file():
        raise FileNotFoundError(archive)
    if not con.execute("SELECT COUNT(*) FROM matches WHERE match_id=?", [match_id]).fetchone()[0]:
        raise ValueError(f"Match {match_id} must be fully processed before rebuilding pose")
    con.execute("BEGIN TRANSACTION")
    try:
        for table in ("pose_metrics", "pose_skeletons", "pose_source_frames"):
            con.execute(f"DELETE FROM {table} WHERE match_id=?", [match_id])
        derived_store.drop_match(con, match_id, ("pose_features_25hz",))
        started = int(time.time())
        metrics, skeletons = ingest_pose(con, match_id, archive)
        con.execute(
            "INSERT INTO processing_runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [
                f"pose_full_v2_{match_id}_{time.time_ns()}",
                match_id,
                started,
                int(time.time()),
                "success",
                0,
                metrics,
                skeletons,
                0,
                0,
                "pose_retention_v2; all source frames and player observations",
            ],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def first_present(row: dict[str, Any], keys: Iterable[str]) -> Any | None:
    """Value of the first of `keys` (case-insensitive) that is present and non-empty in a CSV row."""
    lower = {k.lower(): k for k in row}
    for key in keys:
        actual = lower.get(key.lower())
        if actual and row[actual] not in (None, ""):
            return row[actual]
    return None


EVENT_COLUMNS = (
    "match_id",
    "row_number",
    "timestamp_ms",
    "frame",
    "event_type",
    "player_id",
    "team_id",
    "pressure",
    "time_to_impact",
    "passing_option_ease",
    "epv_total",
    "raw_json",
    "event_id",
    "period",
    "frame_end",
    "end_timestamp_ms",
    "event_subtype",
    "attacking_side",
)
PHASE_COLUMNS = (
    "match_id",
    "row_number",
    "start_timestamp_ms",
    "end_timestamp_ms",
    "start_frame",
    "end_frame",
    "in_possession_phase",
    "out_of_possession_phase",
    "raw_json",
    "period",
    "phase_index",
    "team_in_possession_id",
    "attacking_side",
)


def _frame_clock(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[int, int]:
    """Tracking frame -> match-clock ms. Frames are globally unique; nulls are excluded."""
    return {
        int(f): int(t)
        for f, t in con.execute(
            (
                "SELECT frame, timestamp_ms FROM tracking_ball WHERE match_id = ? AND frame IS NOT NULL "
                "AND timestamp_ms "
                "IS NOT NULL"
            ),
            [match_id],
        ).fetchall()
    }


def _insert_sql(table: str, columns: tuple[str, ...]) -> str:
    """Parameterized `INSERT` statement for the given table and columns."""
    return f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})"


def ingest_events(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> int:
    """Ingest the Dynamic Events CSV of a match.

    SOURCE columns are copied by name; time is derived from the tracking
    frame (unambiguous) rather than the period-overlapping `time_start` string.
    EPV/pressure are only populated on player_possession rows and stay null elsewhere.
    """
    frame_to_time = _frame_clock(con, match_id)
    sql = _insert_sql("dynamic_events", EVENT_COLUMNS)
    rows = []
    count = 0
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, 1):
            frame = _int_or_none(first_present(row, ["frame_start", "frame", "start_frame", "frame_start"]))
            frame_end = _int_or_none(first_present(row, ["frame_end", "end_frame"]))
            ts = frame_to_time.get(frame) if frame is not None else None
            if ts is None:
                ts = parse_timestamp_ms(first_present(row, ["timestamp", "start_timestamp", "event_timestamp"]))
            end_ts = frame_to_time.get(frame_end) if frame_end is not None else None
            rows.append(
                [
                    match_id,
                    idx,
                    ts,
                    frame,
                    first_present(row, ["event_type", "event", "type", "event_name", "event_type_name"]),
                    _int_or_none(first_present(row, ["player_id"])),
                    _int_or_none(first_present(row, ["team_id"])),
                    first_present(row, ["overall_pressure_start", "pressure"]),
                    first_present(row, ["time_to_impact_start", "time_to_impact"]),
                    first_present(row, ["passing_option_ease_start", "passing_option_ease"]),
                    safe_float(first_present(row, ["possession_epv_total", "pass_epv_total", "epv_total"])),
                    json.dumps(row, separators=(",", ":")),
                    first_present(row, ["event_id"]),
                    _int_or_none(first_present(row, ["period"])),
                    frame_end,
                    end_ts,
                    first_present(row, ["event_subtype"]),
                    first_present(row, ["attacking_side"]),
                ]
            )
            if len(rows) >= BATCH_ROWS:
                count += flush(con, sql, rows)
    count += flush(con, sql, rows)
    return count


def ingest_phases(con: duckdb.DuckDBPyConnection, match_id: int, path: Path) -> int:
    """Ingest the phases-of-play CSV with period-aware times from the tracking frames."""
    frame_to_time = _frame_clock(con, match_id)
    sql = _insert_sql("phases_of_play", PHASE_COLUMNS)
    rows = []
    count = 0
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, 1):
            sf = _int_or_none(first_present(row, ["frame_start", "start_frame"]))
            ef = _int_or_none(first_present(row, ["frame_end", "end_frame"]))
            sts = frame_to_time.get(sf) if sf is not None else None
            ets = frame_to_time.get(ef) if ef is not None else None
            rows.append(
                [
                    match_id,
                    idx,
                    sts,
                    ets,
                    sf,
                    ef,
                    first_present(row, ["team_in_possession_phase_type", "in_possession_phase"]),
                    first_present(row, ["team_out_of_possession_phase_type", "out_of_possession_phase"]),
                    json.dumps(row, separators=(",", ":")),
                    _int_or_none(first_present(row, ["period"])),
                    _int_or_none(first_present(row, ["index"])),
                    _int_or_none(first_present(row, ["team_in_possession_id"])),
                    first_present(row, ["attacking_side"]),
                ]
            )
            if len(rows) >= BATCH_ROWS:
                count += flush(con, sql, rows)
    count += flush(con, sql, rows)
    return count


POSE_SOURCES = ("archive", "sample", "none")


def pose_source_path(match_id: int, pose_source: str) -> Path | None:
    """Locate the pose input for a match.

    * ``archive``: the full Hugging Face archive (required for headline results);
    * ``sample``: the official one-phase sample committed upstream, for development
      and real-data checks only; results from it are labelled partial;
    * ``none``: process tracking/events/phases without pose (pose stays unavailable).
    """
    if pose_source == "archive":
        return ROOT / "data" / "raw" / str(match_id) / f"{match_id}_bodypose.jsonl.zip"
    if pose_source == "sample":
        found = sorted((ROOT / "data" / "raw" / "bodypose_sample").glob(f"sample_{match_id}_*.jsonl.gz"))
        return found[0] if found else None
    if pose_source == "none":
        return None
    raise ValueError(f"unknown pose source {pose_source!r}; expected one of {POSE_SOURCES}")


def _sha256(path: Path) -> str:
    """Hex SHA-256 of a file, read in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def record_source_file(con: duckdb.DuckDBPyConnection, match_id: int, role: str, path: Path) -> None:
    """Lineage row (02_SOURCE_REGISTRY.md): file hash plus any verification recorded at download."""
    manifest_path = path.parent / "download_manifest.json"
    revision = verified = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            revision = manifest.get("upstream_revision")
            entry = (manifest.get("files") or {}).get(role) or {}
            verified = entry.get("verified_against")
        except (ValueError, OSError):
            pass
    con.execute("DELETE FROM source_files WHERE match_id=? AND role=?", [match_id, role])
    con.execute(
        "INSERT INTO source_files VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [match_id, role, path.name, path.stat().st_size, _sha256(path), revision, verified, int(time.time())],
    )


def stale_reason(con: duckdb.DuckDBPyConnection, match_id: int, pose_role: str | None) -> str | None:
    """Why an already processed match must be rebuilt, or `None` when it is current.

    A match is current when it carries contract-v2 source lineage (`source_files`) and
    was built from the requested pose source. Stores from older pipelines have no
    lineage rows and would otherwise be reused silently.
    """
    roles = {r[0] for r in con.execute("SELECT role FROM source_files WHERE match_id = ?", [match_id]).fetchall()}
    if "tracking" not in roles:
        return "was processed by an older pipeline (no source lineage)"
    stored = next((role for role in ("bodypose", "bodypose_sample") if role in roles), None)
    if stored != pose_role:
        return f"was processed with pose source '{stored or 'none'}', not the requested '{pose_role or 'none'}'"
    return None


def process_match(
    con: duckdb.DuckDBPyConnection, match_id: int, force: bool = False, pose_source: str = "archive"
) -> None:
    """Ingest one match (metadata, tracking, events, phases, pose) unless already processed.

    `pose_source` is `archive` (full verified file), `sample` (official one-phase sample,
    labelled partial) or `none`. `force` re-ingests a processed match; a match that is
    stale (see `stale_reason`) is re-ingested without it.
    """
    raw = ROOT / "data" / "raw" / str(match_id)
    required = {
        "match": raw / f"{match_id}_match.json",
        "tracking": raw / f"{match_id}_tracking_extrapolated.jsonl",
        "dynamic_events": raw / f"{match_id}_dynamic_events.csv",
        "phases_of_play": raw / f"{match_id}_phases_of_play.csv",
    }
    missing = [name for name, p in required.items() if not p.exists()]
    pose_path = pose_source_path(match_id, pose_source)
    if pose_source == "archive" and (pose_path is None or not pose_path.exists()):
        missing.append("bodypose")
    if missing:
        raise FileNotFoundError(
            f"Match {match_id} is missing raw files: {missing}. Run scripts/pipeline/download_data.py first"
            " (or pass --pose-source sample|none to build a store without the full pose archive)."
        )
    if pose_source == "sample" and pose_path is None:
        LOG.warning("match %s: no official pose sample exists; pose will be unavailable", match_id)
    # The role of the pose file actually used: none when a match has no official sample.
    pose_role = None if pose_path is None else {"archive": "bodypose", "sample": "bodypose_sample"}[pose_source]

    exists = con.execute("SELECT COUNT(*) FROM matches WHERE match_id = ?", [match_id]).fetchone()[0] > 0
    if exists and not force:
        reason = stale_reason(con, match_id, pose_role)
        if reason is None:
            LOG.info("match %s already processed; use --force to rebuild", match_id)
            return
        LOG.warning("match %s %s; rebuilding it", match_id, reason)

    run_id = f"proc_{match_id}_{int(time.time())}"
    started = int(time.time())
    con.execute("BEGIN TRANSACTION")
    try:
        if exists:
            delete_match(con, match_id)
        ingest_match_metadata(con, match_id, required["match"])
        tracking_rows, ball_rows = ingest_tracking(con, match_id, required["tracking"])
        pose_rows = skeleton_rows = 0
        if pose_path is not None:
            pose_rows, skeleton_rows = ingest_pose(con, match_id, pose_path)
        ingest_events(con, match_id, required["dynamic_events"])
        event_rows = con.execute("SELECT COUNT(*) FROM dynamic_events WHERE match_id = ?", [match_id]).fetchone()[0]
        phase_rows = ingest_phases(con, match_id, required["phases_of_play"])
        for role, path in required.items():
            record_source_file(con, match_id, role, path)
        if pose_path is not None:
            record_source_file(con, match_id, pose_role, pose_path)
        pose_status = "unavailable" if pose_path is None else ("full" if pose_source == "archive" else "sample")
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
                f"ball_rows={ball_rows}; pose_status={pose_status}; store_contract=2",
            ],
        )
        con.execute("COMMIT")
        LOG.info(
            "processed %s: tracking players=%s pose=%s (%s) skeletons=%s events=%s phases=%s",
            match_id,
            f"{tracking_rows:,}",
            f"{pose_rows:,}",
            pose_status,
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
    """Command-line entry point: process the matches (or rebuild pose only) and build the indexes."""
    parser = argparse.ArgumentParser(
        description="Process official SkillCorner data into the Defensive Twin DuckDB store."
    )
    parser.add_argument("--matches", nargs="+", type=int, default=CFG["matches"])
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--poses-only", action="store_true", help="Transactionally rebuild full-resolution pose only")
    parser.add_argument("--database", type=Path, default=DB_PATH, help="Target processed database")
    parser.add_argument(
        "--pose-source",
        choices=POSE_SOURCES,
        default="archive",
        help="archive (full HF file, default), sample (official one-phase sample; partial), none",
    )
    parser.add_argument("--skip-assets", action="store_true", help="Do not run the optional UI asset step")
    args = parser.parse_args(argv)

    args.database.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.database))
    try:
        init_schema(con)
        drop_indexes(con)
        removed = remove_synthetic_matches(con)
        if removed:
            LOG.info("Removed synthetic fixtures: %s", removed)
        for match_id in args.matches:
            LOG.info("=== processing match %s ===", match_id)
            if args.poses_only:
                rebuild_pose(con, match_id)
            else:
                process_match(con, match_id, force=args.force, pose_source=args.pose_source)
        create_indexes(con)
        con.execute("ANALYZE")
    finally:
        con.close()
    LOG.info("database ready: %s", args.database)
    if args.poses_only or args.skip_assets:
        return
    from prepare_assets import prepare_assets

    asset_report = prepare_assets()
    if asset_report["errors"]:
        raise ValueError("Local asset mapping errors: " + "; ".join(asset_report["errors"]))
    LOG.info(
        "Prepared %s player photos and %s club logos",
        sum(p["status"] == "matched" for p in asset_report["players"]),
        sum(t["status"] == "matched" for t in asset_report["teams"]),
    )


if __name__ == "__main__":
    main()
