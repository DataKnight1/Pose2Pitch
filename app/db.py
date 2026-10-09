from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import duckdb

from .config import SETTINGS


def database_path() -> Path:
    return Path(SETTINGS["database_path"])


@contextmanager
def connect(read_only: bool = True):
    path = database_path()
    if read_only and not path.exists():
        raise FileNotFoundError(
            f"Processed database not found at {path}. Run RUN_DEFENSIVE_TWIN.bat first."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path), read_only=read_only)
    try:
        yield con
    finally:
        con.close()


def table_exists(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
        [table],
    ).fetchone()
    return bool(row and row[0])
