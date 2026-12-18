"""Versioned analytical storage (derived_v1).

Materializes deterministic derived tables into the processed DuckDB store, next to the
source tables, and records their lineage in a catalog (`derived_tables`). Specs:
02 "Source lineage fields", 06 (table contracts), 07 stages 10-11, 12 (dataset names).

Rules
* Every derived row carries `match_id`, `metric_version` and `pipeline_version`. Several
  metric versions of one table coexist; materializing one version never touches another.
* One catalog row per (table_name, match_id, metric_version) with schema version,
  pipeline version, source revision, input fingerprint, parameters, code commit, row
  count and generation time (UTC).
* The input fingerprint hashes the verified source-file hashes the table depends on, its
  parameters and its versions. Re-materializing is idempotent when the fingerprint is
  unchanged (`up_to_date`) and raises `VersionConflict` when it changed, unless
  `replace=True`. A changed *definition* must bump the metric version instead.
* A (table, match, version) write is one transaction: no partial tables, no orphan
  catalog rows.
* Missing stays missing: derived values are NULL wherever inputs are missing. Pose rows
  exist for every source observation, including null-joint entries (`pose_present` false).
* Nothing here reads optional UI assets or anything outside the processed store.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import duckdb
import numpy as np

from pose2pitch.data.event_windows import DEFAULT_RULES, EVENT_WINDOWS_VERSION, load_event_windows
from pose2pitch.space.kinematics import DEFAULT_WINDOW_MS, KINEMATICS_VERSION, STEP_MS, causal_velocity_sql
from pose2pitch.body.orientation import RESOLVER_VERSION, FacingPolicy, resolve_facing
from pose2pitch.body.pose_features import FEATURES_VERSION, pose_features
from pose2pitch.body.pose_quality import QUALITY_VERSION, QualityPolicy, observation_quality
from pose2pitch.data.sync import PeriodClock, build_period_clocks

DERIVED_SCHEMA_VERSION = "derived_v1"
PIPELINE_VERSION = "store_contract_v2"
POSE_CHUNK_ROWS = 50_000

CATALOG_DDL = """
CREATE TABLE IF NOT EXISTS derived_tables (
    table_name VARCHAR NOT NULL,
    match_id BIGINT NOT NULL,
    metric_version VARCHAR NOT NULL,
    schema_version VARCHAR NOT NULL,
    pipeline_version VARCHAR NOT NULL,
    source_revision VARCHAR,
    input_fingerprint VARCHAR NOT NULL,
    input_sources_json VARCHAR NOT NULL,
    params_json VARCHAR NOT NULL,
    code_commit VARCHAR,
    code_dirty BOOLEAN,
    row_count BIGINT NOT NULL,
    generated_at_utc VARCHAR NOT NULL
)"""


class VersionConflict(RuntimeError):
    """The stored (table, match, version) was built from different inputs or parameters."""


@dataclass(frozen=True)
class TableSpec:
    """Definition of one derived table: version, columns, key, source roles, builder and parameters."""

    name: str
    metric_version: str
    ddl: str  # column list (without the lineage columns)
    key_columns: tuple[str, ...]  # unique within (match_id, metric_version)
    input_roles: tuple[str, ...]  # source_files roles whose hashes enter the fingerprint
    builder: Callable[..., int]  # (con, spec, match_id) -> inserted rows
    params: dict[str, Any] = field(default_factory=dict)
    schema_version: str = DERIVED_SCHEMA_VERSION

    @property
    def dataset_name(self) -> str:
        """docs/development.md: `{table}__schema-{schema_version}__metric-{metric_version}`."""
        return f"{self.name}__schema-{self.schema_version}__metric-{self.metric_version}"


LINEAGE_COLUMNS = "metric_version VARCHAR NOT NULL, pipeline_version VARCHAR NOT NULL"


def ensure_schema(con: duckdb.DuckDBPyConnection, specs: dict[str, TableSpec] | None = None) -> None:
    """Create the lineage catalog and every derived table if they do not exist."""
    con.execute(CATALOG_DDL)
    for spec in (specs or TABLES).values():
        con.execute(f"CREATE TABLE IF NOT EXISTS {spec.name} ({spec.ddl}, {LINEAGE_COLUMNS})")


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    """Column names of a table in the store."""
    return [row[0] for row in con.execute(f"DESCRIBE {table}").fetchall()]


def insert_columns(con: duckdb.DuckDBPyConnection, table: str, columns: dict[str, np.ndarray]) -> int:
    """Bulk insert from a dict of equal-length numpy arrays (NaN / None -> NULL)."""
    if not columns:
        return 0
    n = len(next(iter(columns.values())))
    if n == 0:
        return 0
    con.register("_derived_chunk", columns)
    try:
        names = ", ".join(columns)
        con.execute(f"INSERT INTO {table} ({names}) SELECT {names} FROM _derived_chunk")
    finally:
        con.unregister("_derived_chunk")
    return n


# --------------------------------------------------------------------------- lineage


def _git_state(root: Path) -> dict[str, Any]:
    """Git commit and dirty flag of the repository (lazy import to avoid a cycle)."""
    from pose2pitch.research.experiment import git_state

    return git_state(root)


def input_sources(con: duckdb.DuckDBPyConnection, match_id: int, roles: tuple[str, ...]) -> list[dict[str, Any]]:
    """Verified source files for `match_id` restricted to `roles` (sorted, deterministic)."""
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if "source_files" not in tables:
        return [{"role": role, "sha256": None, "status": "lineage_unknown"} for role in roles]
    rows = con.execute(
        """SELECT role, file_name, sha256, upstream_revision FROM source_files
                          WHERE match_id = ? ORDER BY role, file_name""",
        [match_id],
    ).fetchall()
    found = [{"role": r, "file_name": f, "sha256": s, "upstream_revision": u} for r, f, s, u in rows if r in roles]
    return found


def fingerprint(spec: TableSpec, sources: list[dict[str, Any]]) -> str:
    """SHA-256 over the table version, pipeline version, parameters and input file hashes."""
    payload = {
        "table": spec.name,
        "metric_version": spec.metric_version,
        "schema_version": spec.schema_version,
        "pipeline_version": PIPELINE_VERSION,
        "params": spec.params,
        "sources": [(s.get("role"), s.get("file_name"), s.get("sha256")) for s in sources],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def catalog(
    con: duckdb.DuckDBPyConnection, table_name: str | None = None, match_id: int | None = None
) -> list[dict[str, Any]]:
    """Lineage catalog rows (`derived_tables`), optionally filtered by table and match."""
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if "derived_tables" not in tables:
        return []
    sql, params = "SELECT * FROM derived_tables WHERE 1=1", []
    if table_name is not None:
        sql, params = sql + " AND table_name = ?", params + [table_name]
    if match_id is not None:
        sql, params = sql + " AND match_id = ?", params + [match_id]
    cursor = con.execute(sql + " ORDER BY table_name, match_id, metric_version", params)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


# --------------------------------------------------------------------------- materialize


def materialize(
    con: duckdb.DuckDBPyConnection,
    table_name: str,
    match_id: int,
    replace: bool = False,
    specs: dict[str, TableSpec] | None = None,
    root: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Build one derived table for one match. Returns {status, rows, fingerprint}.

    status: `written` | `replaced` | `up_to_date` | `skipped_no_input`. `force` rebuilds an
    up-to-date entry (same inputs; refreshes code lineage); it never overrides a conflict.
    """
    specs = specs or TABLES
    spec = specs[table_name]
    ensure_schema(con, {table_name: spec})
    sources = input_sources(con, match_id, spec.input_roles)
    digest = fingerprint(spec, sources)
    existing = catalog(con, table_name, match_id)
    existing = next((row for row in existing if row["metric_version"] == spec.metric_version), None)
    if existing is not None and existing["input_fingerprint"] == digest and not force:
        return {"status": "up_to_date", "rows": existing["row_count"], "fingerprint": digest}
    if existing is not None and existing["input_fingerprint"] != digest and not replace:
        raise VersionConflict(
            f"{table_name} {spec.metric_version} for match {match_id} was built from different inputs "
            f"(stored {existing['input_fingerprint'][:12]}, now {digest[:12]}). Bump the metric version if the "
            "definition changed, or pass replace=True (--replace) to rebuild it from the current inputs."
        )
    git = _git_state(root or Path(__file__).resolve().parents[2])
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(
            f"DELETE FROM {table_name} WHERE match_id = ? AND metric_version = ?", [match_id, spec.metric_version]
        )
        con.execute(
            "DELETE FROM derived_tables WHERE table_name = ? AND match_id = ? AND metric_version = ?",
            [table_name, match_id, spec.metric_version],
        )
        rows = spec.builder(con, spec, match_id)
        if rows == 0 and existing is None:
            con.execute("ROLLBACK")
            return {"status": "skipped_no_input", "rows": 0, "fingerprint": digest}
        revisions = sorted({s["upstream_revision"] for s in sources if s.get("upstream_revision")})
        con.execute(
            "INSERT INTO derived_tables VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                table_name,
                match_id,
                spec.metric_version,
                spec.schema_version,
                PIPELINE_VERSION,
                ",".join(revisions) or None,
                digest,
                json.dumps(sources, sort_keys=True, default=str),
                json.dumps(spec.params, sort_keys=True, default=str),
                git.get("git_commit"),
                git.get("dirty_worktree"),
                rows,
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            ],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"status": "replaced" if existing is not None else "written", "rows": rows, "fingerprint": digest}


def export_parquet(
    con: duckdb.DuckDBPyConnection,
    table_name: str,
    match_id: int,
    out_root: Path,
    specs: dict[str, TableSpec] | None = None,
) -> Path:
    """Write `{out_root}/{dataset_name}/match_id={id}/data.parquet` plus `_lineage.json`."""
    spec = (specs or TABLES)[table_name]
    entry = next(
        (row for row in catalog(con, table_name, match_id) if row["metric_version"] == spec.metric_version), None
    )
    if entry is None:
        raise KeyError(f"{table_name} {spec.metric_version} has not been materialized for match {match_id}")
    folder = Path(out_root) / spec.dataset_name / f"match_id={match_id}"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "data.parquet"
    columns = [c for c in _columns(con, table_name) if c != "match_id"]
    order = ", ".join(spec.key_columns)
    path_literal = str(target).replace("'", "''")
    con.execute(f"""COPY (SELECT {', '.join(columns)} FROM {table_name}
                         WHERE match_id = {int(match_id)} AND metric_version = '{spec.metric_version}' ORDER BY {order})
                    TO '{path_literal}' (FORMAT PARQUET)""")
    (folder / "_lineage.json").write_text(
        json.dumps(entry, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    return target


# --------------------------------------------------------------------------- builders


def match_clocks(con: duckdb.DuckDBPyConnection, match_id: int) -> tuple[PeriodClock, ...]:
    """Per-period clocks from the store (same query as `services.period_clocks`, uncached)."""
    return build_period_clocks(
        con.execute(
            """SELECT period, MIN(timestamp_ms), MAX(timestamp_ms), MIN(frame), MAX(frame)
           FROM tracking_ball WHERE match_id = ? AND period IS NOT NULL AND timestamp_ms IS NOT NULL
           GROUP BY period ORDER BY period""",
            [match_id],
        ).fetchall()
    )


def _build_event_window(con: duckdb.DuckDBPyConnection, spec: TableSpec, match_id: int) -> int:
    """Builder of `event_window`: the Dynamic Events windows of one match."""
    clocks = match_clocks(con, match_id)
    rows = load_event_windows(con, match_id, clocks, DEFAULT_RULES)
    if not rows:
        return 0
    names = [
        "match_id",
        "event_id",
        "event_type",
        "role_in_event",
        "player_id",
        "team_id",
        "period",
        "anchor_frame",
        "anchor_timestamp_ms",
        "anchor_clock_ms",
        "window_start_ms",
        "window_end_ms",
        "clipped_to_period",
        "selection_rule",
        "epv_total",
        "pressure",
    ]
    columns = {name: np.array([row[name] for row in rows], dtype=object) for name in names}
    columns["metric_version"] = np.full(len(rows), spec.metric_version, dtype=object)
    columns["pipeline_version"] = np.full(len(rows), PIPELINE_VERSION, dtype=object)
    return insert_columns(con, spec.name, columns)


def _build_player_kinematics(con: duckdb.DuckDBPyConnection, spec: TableSpec, match_id: int) -> int:
    """Builder of `player_kinematics_10hz`: causal velocity per player and frame, in SQL."""
    window_rows = spec.params["window_ms"] // STEP_MS
    before = con.execute(
        f"SELECT COUNT(*) FROM {spec.name} WHERE match_id = ? AND metric_version = ?", [match_id, spec.metric_version]
    ).fetchone()[0]
    con.execute(
        f"""
        INSERT INTO {spec.name} (match_id, period, timestamp_ms, frame, player_id, x_m, y_m, is_detected,
                                 vx_mps, vy_mps, speed_mps, velocity_window_detected, metric_version, pipeline_version)
        SELECT match_id, period, timestamp_ms, frame, player_id, x, y, is_detected,
               CASE WHEN complete THEN vx END, CASE WHEN complete THEN vy END,
               CASE WHEN complete THEN sqrt(vx * vx + vy * vy) END,
               CASE WHEN complete THEN win_detected END, ?, ?
        FROM (SELECT *, win_n = {window_rows + 1} AND win_span_ms = {window_rows * STEP_MS}
                        AND vx IS NOT NULL AND vy IS NOT NULL AS complete
              FROM (SELECT match_id, period, timestamp_ms, frame, player_id, x, y, is_detected,
                  {causal_velocity_sql(window_rows)}
                    FROM tracking_players
                    WHERE match_id = ? AND period IS NOT NULL AND timestamp_ms IS NOT NULL
                          AND x IS NOT NULL AND y IS NOT NULL))
        ORDER BY period, player_id, timestamp_ms""",
        [spec.metric_version, PIPELINE_VERSION, match_id],
    )
    after = con.execute(
        f"SELECT COUNT(*) FROM {spec.name} WHERE match_id = ? AND metric_version = ?", [match_id, spec.metric_version]
    ).fetchone()[0]
    return after - before


POSE_COLUMNS = (
    "match_id",
    "period",
    "timestamp_ms",
    "pose_frame",
    "player_id",
    "source_observation",
    "pose_present",
    "n_valid_joints",
    "n_high_uncertainty",
    "median_error_cm",
    "worst_core_error_cm",
    "quality_flags",
    "usable_torso",
    "usable_head",
    "usable_lower_body",
    "facing_status",
    "torso_facing_deg",
    "body_axis_deg",
    "orientation_confidence",
    "n_agreeing_signals",
    "resolution_method",
    "shoulder_chirality_deg",
    "hip_chirality_deg",
    "head_direction_deg",
    "head_method",
    "head_torso_delta_deg",
    "shoulder_hip_delta_deg",
    "left_knee_flexion_deg",
    "right_knee_flexion_deg",
    "stance_width_m",
    "trunk_lean_deg",
)


def pose_feature_row(joints: dict | None, facing_policy: FacingPolicy, quality_policy: QualityPolicy) -> dict[str, Any]:
    """Pose-only derived values for one observation (no tracking, no velocity, no ball)."""
    quality = observation_quality(joints, None, quality_policy)
    facing = resolve_facing(joints, facing_policy)
    features = pose_features(
        joints, facing_policy=facing_policy, quality_policy=quality_policy, facing=facing, quality=quality
    )
    resolved = facing["status"] == "resolved"
    present = quality["pose_present"]
    signals = facing.get("signals") or {}
    return {
        "pose_present": present,
        "n_valid_joints": quality.get("n_valid_joints") if present else None,
        "n_high_uncertainty": quality.get("n_high_uncertainty") if present else None,
        "median_error_cm": quality.get("median_error_cm"),
        "worst_core_error_cm": quality.get("worst_core_error_cm"),
        "quality_flags": ",".join(quality["flags"]) if quality["flags"] else None,
        "usable_torso": quality["usable"]["torso_orientation"] if present else None,
        "usable_head": quality["usable"]["head_direction"] if present else None,
        "usable_lower_body": quality["usable"]["lower_body"] if present else None,
        "facing_status": facing["status"],
        # Torso facing only when the resolver accepted it (docs/architecture.md); never the raw axis.
        "torso_facing_deg": facing["facing_deg"] if resolved else None,
        "body_axis_deg": facing["body_axis_deg"],
        "orientation_confidence": facing["orientation_confidence"] if resolved else None,
        "n_agreeing_signals": facing["n_agreeing_signals"] if present else None,
        "resolution_method": facing["resolution_method"] if resolved else None,
        "shoulder_chirality_deg": signals.get("shoulder_chirality_deg"),
        "hip_chirality_deg": signals.get("hip_chirality_deg"),
        "head_direction_deg": signals.get("head_direction_deg"),
        "head_method": signals.get("head_method"),
        "head_torso_delta_deg": features["head_torso_delta_deg"],
        "shoulder_hip_delta_deg": features["shoulder_hip_delta_deg"],
        "left_knee_flexion_deg": features["left_knee_flexion_deg"],
        "right_knee_flexion_deg": features["right_knee_flexion_deg"],
        "stance_width_m": features["stance_width_m"],
        "trunk_lean_deg": features["trunk_lean_deg"],
    }


def _build_pose_features(con: duckdb.DuckDBPyConnection, spec: TableSpec, match_id: int) -> int:
    """Builder of `pose_features_25hz`: facing_v2, quality and posture features per measured pose."""
    facing_policy = FacingPolicy(**spec.params["facing_policy"])
    quality_policy = QualityPolicy(**spec.params["quality_policy"])
    reader = con.cursor()  # separate cursor: inserts on `con` must not reset the scan
    try:
        reader.execute(
            """SELECT match_id, period, timestamp_ms, pose_frame, player_id, source_observation, joints_json
                          FROM pose_skeletons WHERE match_id = ? ORDER BY source_observation""",
            [match_id],
        )
        total = 0
        while True:
            batch = reader.fetchmany(POSE_CHUNK_ROWS)
            if not batch:
                break
            rows = []
            for match, period, ts, pose_frame, player_id, observation, text in batch:
                joints = json.loads(text) if text else None
                row = {
                    "match_id": match,
                    "period": period,
                    "timestamp_ms": ts,
                    "pose_frame": pose_frame,
                    "player_id": player_id,
                    "source_observation": observation,
                }
                row.update(pose_feature_row(joints or None, facing_policy, quality_policy))
                rows.append(row)
            columns = {name: np.array([row[name] for row in rows], dtype=object) for name in POSE_COLUMNS}
            columns["metric_version"] = np.full(len(rows), spec.metric_version, dtype=object)
            columns["pipeline_version"] = np.full(len(rows), PIPELINE_VERSION, dtype=object)
            total += insert_columns(con, spec.name, columns)
        return total
    finally:
        reader.close()


def _pose_params() -> dict[str, Any]:
    """Parameters of `pose_features_25hz` (facing policy, quality policy, versions) for the fingerprint."""
    from pose2pitch.config import SETTINGS

    facing = FacingPolicy.from_config(SETTINGS.get("research", {}).get("facing_resolver"))
    return {
        "facing_policy": asdict(facing),
        "quality_policy": asdict(QualityPolicy()),
        "resolver_version": RESOLVER_VERSION,
        "quality_version": QUALITY_VERSION,
        "inputs": "pose_skeletons.joints_json only (no tracking, velocity or ball)",
    }


TABLES: dict[str, TableSpec] = {
    "event_window": TableSpec(
        name="event_window",
        metric_version=EVENT_WINDOWS_VERSION,
        ddl="""match_id BIGINT NOT NULL, event_id VARCHAR NOT NULL, event_type VARCHAR, role_in_event VARCHAR,
               player_id BIGINT, team_id BIGINT, period INTEGER, anchor_frame BIGINT, anchor_timestamp_ms BIGINT,
               anchor_clock_ms BIGINT, window_start_ms BIGINT, window_end_ms BIGINT, clipped_to_period BOOLEAN,
               selection_rule VARCHAR NOT NULL, epv_total DOUBLE, pressure VARCHAR""",
        key_columns=("event_id", "selection_rule"),
        input_roles=("match", "tracking", "dynamic_events"),
        builder=_build_event_window,
        params={"rules": [asdict(rule) for rule in DEFAULT_RULES]},
    ),
    "player_kinematics_10hz": TableSpec(
        name="player_kinematics_10hz",
        metric_version=KINEMATICS_VERSION,
        ddl="""match_id BIGINT NOT NULL, period INTEGER NOT NULL, timestamp_ms BIGINT NOT NULL, frame BIGINT,
               player_id BIGINT NOT NULL, x_m DOUBLE, y_m DOUBLE, is_detected BOOLEAN, vx_mps DOUBLE, vy_mps DOUBLE,
               speed_mps DOUBLE, velocity_window_detected BOOLEAN""",
        key_columns=("period", "player_id", "timestamp_ms"),
        input_roles=("match", "tracking"),
        builder=_build_player_kinematics,
        params={"window_ms": DEFAULT_WINDOW_MS, "estimator": "causal least-squares slope, complete window required"},
    ),
    "pose_features_25hz": TableSpec(
        name="pose_features_25hz",
        metric_version=FEATURES_VERSION,
        ddl="""match_id BIGINT NOT NULL, period INTEGER, timestamp_ms BIGINT, pose_frame BIGINT, player_id BIGINT,
               source_observation BIGINT NOT NULL, pose_present BOOLEAN NOT NULL, n_valid_joints INTEGER,
               n_high_uncertainty INTEGER, median_error_cm DOUBLE, worst_core_error_cm DOUBLE, quality_flags VARCHAR,
               usable_torso BOOLEAN, usable_head BOOLEAN, usable_lower_body BOOLEAN, facing_status VARCHAR,
               torso_facing_deg DOUBLE, body_axis_deg DOUBLE, orientation_confidence DOUBLE, n_agreeing_signals INTEGER,
               resolution_method VARCHAR, shoulder_chirality_deg DOUBLE, hip_chirality_deg DOUBLE,
               head_direction_deg DOUBLE, head_method VARCHAR, head_torso_delta_deg DOUBLE,
               shoulder_hip_delta_deg DOUBLE, left_knee_flexion_deg DOUBLE, right_knee_flexion_deg DOUBLE,
               stance_width_m DOUBLE, trunk_lean_deg DOUBLE""",
        key_columns=("source_observation",),
        input_roles=("match", "tracking", "bodypose", "bodypose_sample"),
        builder=_build_pose_features,
        params=_pose_params(),
    ),
}


def drop_match(con: duckdb.DuckDBPyConnection, match_id: int, tables: tuple[str, ...] | None = None) -> None:
    """Remove a match's derived rows and catalog entries (all versions).

    Called when its source tables are rebuilt, so derived data can never outlive the
    inputs it came from.
    """
    present = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    for name in tables or tuple(TABLES):
        if name in present:
            con.execute(f"DELETE FROM {name} WHERE match_id = ?", [match_id])
        if "derived_tables" in present:
            con.execute("DELETE FROM derived_tables WHERE table_name = ? AND match_id = ?", [name, match_id])


def integrity_problems(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Catalog vs table consistency: counts, key uniqueness, orphan rows, lineage columns."""
    found: list[str] = []
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if "derived_tables" not in tables:
        return found
    for entry in catalog(con):
        name, match_id, version = entry["table_name"], entry["match_id"], entry["metric_version"]
        if name not in tables:
            found.append(f"{name}: catalogued but table missing")
            continue
        actual = con.execute(
            f"SELECT COUNT(*) FROM {name} WHERE match_id = ? AND metric_version = ?", [match_id, version]
        ).fetchone()[0]
        if actual != entry["row_count"]:
            found.append(
                f"{name} {version} match {match_id}: catalog says {entry['row_count']} rows, table has {actual}"
            )
        spec = TABLES.get(name)
        if spec is not None:
            keys = ", ".join(spec.key_columns)
            duplicated = con.execute(
                f"""SELECT COUNT(*) FROM (SELECT {keys} FROM {name} WHERE match_id = ? AND metric_version = ?
                                         GROUP BY {keys} HAVING COUNT(*) > 1)""",
                [match_id, version],
            ).fetchone()[0]
            if duplicated:
                found.append(f"{name} {version} match {match_id}: {duplicated} duplicated keys ({keys})")
    for name in sorted(tables & set(TABLES)):
        orphans = con.execute(f"""SELECT COUNT(*) FROM (SELECT DISTINCT match_id, metric_version FROM {name}) t
                                  WHERE NOT EXISTS (SELECT 1 FROM derived_tables d WHERE d.table_name = '{name}'
                                  AND d.match_id = t.match_id AND d.metric_version = t.metric_version)""").fetchone()[0]
        if orphans:
            found.append(f"{name}: {orphans} (match, version) groups without a catalog entry")
        if name == "pose_features_25hz":
            leaked = con.execute("""SELECT COUNT(*) FROM pose_features_25hz WHERE NOT pose_present AND
                (torso_facing_deg IS NOT NULL OR body_axis_deg IS NOT NULL OR left_knee_flexion_deg IS NOT NULL
                 OR stance_width_m IS NOT NULL OR trunk_lean_deg IS NOT NULL)""").fetchone()[0]
            unresolved = con.execute("""SELECT COUNT(*) FROM pose_features_25hz
                WHERE facing_status <> 'resolved' AND torso_facing_deg IS NOT NULL""").fetchone()[0]
            if leaked:
                found.append(f"pose_features_25hz: {leaked} rows without pose carry pose-derived values")
            if unresolved:
                found.append(f"pose_features_25hz: {unresolved} unresolved rows carry a torso facing")
    return found
