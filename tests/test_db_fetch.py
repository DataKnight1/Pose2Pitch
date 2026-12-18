"""NULL-preserving conversion of DuckDB results to NumPy arrays (pose2pitch/data/db.py)."""

import duckdb
import numpy as np

from pose2pitch.data.db import fetch_arrays


def test_nulls_are_never_turned_into_zero():
    with duckdb.connect() as con:
        out = fetch_arrays(
            con.execute("SELECT * FROM (VALUES (1, 1.5, 'a', TRUE), (NULL, NULL, NULL, NULL)) t(i, f, s, b)")
        )
    assert out["i"][0] == 1 and np.isnan(out["i"][1])
    assert out["f"][0] == 1.5 and np.isnan(out["f"][1])
    assert out["s"].tolist() == ["a", None]
    assert out["b"][0] == 1 and np.isnan(out["b"][1])


def test_columns_without_nulls_keep_their_dtype():
    with duckdb.connect() as con:
        out = fetch_arrays(con.execute("SELECT range AS i, range * 0.5 AS f FROM range(3)"))
    assert out["i"].dtype.kind == "i" and out["f"].tolist() == [0.0, 0.5, 1.0]
