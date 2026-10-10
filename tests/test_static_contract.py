"""Entry points and optional asset folders that the launcher and frontend expect."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_required_entrypoints_exist():
    for rel in [
        "RUN_DEFENSIVE_TWIN.bat",
        "scripts/download_data.py",
        "scripts/process_data.py",
        "app/server.py",
        "web/index.html",
        "web/js/app.js",
        "config/settings.json",
    ]:
        assert (ROOT / rel).exists(), rel


def test_optional_assets_are_present_as_directories():
    for team_id in (1802, 871, 869, 866):
        assert (ROOT / "web" / "assets" / "teams" / str(team_id) / "players").is_dir()
