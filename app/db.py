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


def fetch_arrays(cursor) -> dict:
    """`cursor.fetchnumpy()` with NULLs preserved.

    DuckDB returns NumPy masked arrays for nullable columns and `np.asarray` silently
    replaces masked numbers with 0. Here numeric NULLs become NaN (integers with NULLs
    are promoted to float) and object NULLs become None.
    """
    import numpy as np

    out = {}
    for name, column in cursor.fetchnumpy().items():
        if isinstance(column, np.ma.MaskedArray):
            mask = np.ma.getmaskarray(column)
            if column.dtype.kind in "iub":
                out[name] = column.data if not mask.any() else np.where(mask, np.nan, column.data.astype(float))
            elif column.dtype.kind == "f":
                out[name] = np.where(mask, np.nan, column.data)
            else:
                data = column.data.astype(object)
                data[mask] = None
                out[name] = data
        else:
            out[name] = np.asarray(column)
    return out
