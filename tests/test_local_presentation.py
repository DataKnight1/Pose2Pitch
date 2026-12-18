"""Optional presentation assets and fixture clean-up: names, aliases, idempotence."""

from contextlib import contextmanager
from pathlib import Path

import duckdb
import pytest

from pose2pitch.data.maintenance import MATCH_TABLES, remove_synthetic_matches
from pose2pitch.data.visual_assets import full_name, match_photo, name_key


def test_names_keep_source_spelling_but_match_punctuation_and_accents():
    player = {"id": 1, "first_name": " Ren\u00e9 ", "last_name": " O'Smith ", "short_name": "R. O'Smith"}
    assert full_name(player) == "Ren\u00e9 O'Smith"
    assert name_key("Ren\u00e9 O'Smith") == name_key("Rene O\u2019Smith")
    assert match_photo(player, [Path("Rene O\u2019Smith.png")], []) == Path("Rene O\u2019Smith.png")


def test_aliases_are_explicit_and_ambiguous_names_are_rejected():
    player = {"id": 2, "first_name": "Alexandra", "last_name": "Example"}
    assert match_photo(player, [Path("Alex Example.png")], []) is None
    assert match_photo(player, [Path("Alex Example.png")], ["Alex Example"]) == Path("Alex Example.png")
    with pytest.raises(ValueError, match="Ambiguous"):
        match_photo(player, [Path("Alexandra Example.png"), Path("Alex Example.png")], ["Alex Example"])


def test_cleanup_preserves_real_match_and_is_idempotent():
    with duckdb.connect() as con:
        con.execute("CREATE TABLE matches(match_id BIGINT, source_kind VARCHAR)")
        con.execute("INSERT INTO matches VALUES (1, 'skillcorner'), (2, 'synthetic-demo')")
        for table in MATCH_TABLES[:-1]:
            con.execute(f"CREATE TABLE {table}(match_id BIGINT, value VARCHAR)")
            con.execute(f"INSERT INTO {table} VALUES (1, 'keep'), (2, 'remove')")
        assert remove_synthetic_matches(con) == [2]
        for table in MATCH_TABLES:
            assert con.execute(f"SELECT match_id FROM {table}").fetchall() == [(1,)]
        assert remove_synthetic_matches(con) == []


def test_match_picker_excludes_demo_and_unconfigured_fixtures(monkeypatch):
    from pose2pitch.data import services

    with duckdb.connect() as con:
        con.execute("""CREATE TABLE matches(match_id BIGINT, source_kind VARCHAR,
          date_time VARCHAR, home_team_id BIGINT, home_team_name VARCHAR,
          away_team_id BIGINT, away_team_name VARCHAR, home_score INT, away_score INT,
          pitch_length DOUBLE, pitch_width DOUBLE)""")
        con.execute(
            (
                "INSERT INTO matches(match_id,source_kind) VALUES "
                "(1925299,'skillcorner'),(999000,'synthetic-demo'),(42,'skillcorner')"
            )
        )

        @contextmanager
        def connection():
            """Stand-in for `services.connect` that yields the test store."""
            yield con

        monkeypatch.setattr(services, "connect", connection)
        assert [row["match_id"] for row in services.list_matches()] == [1925299]
