"""Entry points and optional asset folders that the launcher and frontend expect."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_required_entrypoints_exist():
    for rel in [
        "RUN_DEFENSIVE_TWIN.bat",
        "scripts/pipeline/download_data.py",
        "scripts/pipeline/process_data.py",
        "pose2pitch/api/server.py",
        "web/index.html",
        "web/js/app.js",
        "config/settings.json",
    ]:
        assert (ROOT / rel).exists(), rel


def test_optional_assets_are_present_as_directories():
    for team_id in (1802, 871, 869, 866):
        assert (ROOT / "web" / "assets" / "teams" / str(team_id) / "players").is_dir()


def test_launcher_requires_python_311_and_keeps_crlf_line_endings():
    launcher = (ROOT / "RUN_DEFENSIVE_TWIN.bat").read_text(encoding="utf-8")
    # NumPy 2.3 (pinned) needs Python 3.11: the launcher checks the interpreter it finds and the .venv one.
    assert launcher.count("sys.version_info < (3, 11)") == 2
    assert "3.10" not in launcher
    assert "*.bat text eol=crlf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")
