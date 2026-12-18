"""Repository hygiene: no tracked data, oversized files or secrets."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import repo_hygiene  # noqa: E402


def test_repository_is_clean():
    assert repo_hygiene.violations(repo_hygiene.tracked_files()) == []


def test_match_packages_and_generated_output_are_never_committed(tmp_path):
    files = ["fixture.P2P", "small.p2p.part", "portal-dist/index.html"]
    assert len(repo_hygiene.violations(files, tmp_path)) == 3


def test_violations_are_detected(tmp_path):
    (tmp_path / "data" / "raw" / "1925299").mkdir(parents=True)
    (tmp_path / "data" / "raw" / "1925299" / "1925299_match.json").write_text("{}")
    (tmp_path / "data" / "raw" / ".gitkeep").write_text("")
    (tmp_path / "big.parquet").write_bytes(b"0" * (repo_hygiene.MAX_DATA_BYTES + 1))
    (tmp_path / "config.json").write_text('{"token": "hf_' + "a" * 34 + '"}')
    files = ["data/raw/1925299/1925299_match.json", "data/raw/.gitkeep", "big.parquet", "config.json"]
    found = "\n".join(repo_hygiene.violations(files, tmp_path))
    assert "reserved for local data" in found and "SkillCorner source file" in found
    assert "big.parquet" in found and "hugging face token" in found
    assert "data/raw/.gitkeep" not in found


def test_only_the_film_may_exceed_the_general_size_limit(tmp_path: Path) -> None:
    """The published film has its own cap; any other large file is still refused."""
    film: Path = tmp_path / "web" / "film" / "pose2pitch-film.mp4"
    film.parent.mkdir(parents=True)
    film.write_bytes(b"0" * (repo_hygiene.MAX_ANY_BYTES + 1))
    other: Path = tmp_path / "web" / "film" / "extra.mp4"
    other.write_bytes(b"0" * (repo_hygiene.MAX_ANY_BYTES + 1))
    found: str = "\n".join(repo_hygiene.violations(["web/film/pose2pitch-film.mp4", "web/film/extra.mp4"], tmp_path))
    assert "pose2pitch-film.mp4" not in found
    assert "extra.mp4" in found
