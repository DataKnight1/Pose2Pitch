"""Regression tests for redacting workstation paths."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_commits import commits, problems
from repo_hygiene import private_path_findings


def test_private_path_detection():
    assert private_path_findings("Use D" + r":\private\project") == ["absolute Windows drive path"]
    assert private_path_findings("Use Q" + ":/private/project") == ["absolute Windows drive path"]
    assert private_path_findings("Use /" + "Users/sample/project") == ["workstation home path"]
    assert private_path_findings("https://example.test/Users/sample/project .venv\\Scripts\\activate") == []


def test_tracks_full_commit_messages_without_echoing_paths(tmp_path):
    def git(*args):
        """Run Git against the temporary test repository."""
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True)

    git("init", "-q")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "Describe the change",
        "-m",
        "Workspace: D" + r":\private\project",
    )
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "Second clean change",
    )
    rows = commits("HEAD", tmp_path)
    assert len(rows) == 2
    assert problems(rows) == [f"{rows[0][0]}: possible absolute Windows drive path in commit message"]
