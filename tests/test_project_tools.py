"""Commit-message policy check and release-note extraction (tools/check_commits.py, tools/release_notes.py)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_commits  # noqa: E402
import release_notes  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    """Run git in a scratch repository with a fixed identity."""
    env = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", "-C", str(repo), *env, *args], capture_output=True, text=True, check=True).stdout


def test_commit_policy_flags_long_and_unfinished_subjects_but_skips_merges(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "Base")
    _git(tmp_path, "checkout", "-q", "-b", "feature")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "Docs: a subject that fits")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "x" * 73)
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "fixup! Docs: a subject that fits")
    _git(tmp_path, "checkout", "-q", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "Main moves on")
    _git(tmp_path, "checkout", "-q", "feature")
    _git(
        tmp_path,
        "merge",
        "-q",
        "--no-edit",
        "-m",
        "Merge main into the feature branch with a long generated subject",
        "main",
    )
    rows = check_commits.commits("main..feature", tmp_path)
    assert [parents for _, parents, _ in rows] == [1, 1, 1, 2]
    found = check_commits.problems(rows)
    assert len(found) == 2
    assert "73 characters" in found[0] and "unfinished commit (fixup!)" in found[1]


def test_release_notes_come_from_the_tagged_changelog_section():
    changelog = (
        "# Changelog\n\n## [Unreleased]\n\n- next\n\n## [v1.2.0] - 2026-12-01\n\n### Added\n- A\n\n## [v1.1.0]\n- B\n"
    )
    assert release_notes.section(changelog, "v1.2.0") == "### Added\n- A"
    assert release_notes.section(changelog, "1.1.0") == "- B"
    assert release_notes.section(changelog, "v9.9.9") is None
