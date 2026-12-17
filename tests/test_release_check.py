"""Release checks: history scan, requirement pins and competition README limits."""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release_check as rc  # noqa: E402


def git(repo, *args):
    """Run a git command in `repo` (fails the test on error)."""
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_history_scan_finds_data_removed_from_the_tree(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    raw = tmp_path / "data" / "raw" / "1925299"
    raw.mkdir(parents=True)
    (raw / "1925299_dynamic_events.csv").write_text("a,b\n")
    (tmp_path / "notes.md").write_text("token hf_" + "a" * 34 + "\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "oops")
    git(tmp_path, "rm", "-q", "-r", "data", "notes.md")
    git(tmp_path, "commit", "-q", "-m", "remove")
    found = rc.history_violations(tmp_path)
    assert any("reserved data path" in f for f in found)
    assert any("SkillCorner source file name" in f for f in found)
    assert any("hugging face token" in f for f in found)


def test_unpinned_requirements(tmp_path):
    (tmp_path / "requirements.txt").write_text("numpy==2.3.3\nfastapi>=0.1  # loose\n# comment\n-r other.txt\n")
    assert rc.unpinned_requirements(tmp_path) == ["requirements.txt:2: 'fastapi>=0.1' is not pinned with =="]


def test_readme_limits_ignore_code_and_count_tables_and_figures():
    text = (
        "# Title\n\nOne two three.\n\n```bash\nmany words inside code are not counted at all\n```\n\n"
        "| a | b |\n|---|---|\n| x | y |\n\n![fig](fig.png)\n"
    )
    limits = rc.readme_limits(text)
    assert limits["tables"] == 1 and limits["figures"] == 1 and limits["ok"]
    assert limits["words"] == 9  # Title One two three a b x y fig
    assert not rc.readme_limits("| a |\n|---|\n" * 3)["ok"]  # three tables
    assert not rc.readme_limits("word " * 1001)["ok"]


def test_history_scan_finds_workstation_paths_in_blob_and_commit_body(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "notes.md").write_text("Workspace: D" + r":\private\project")
    git(tmp_path, "add", "notes.md")
    git(tmp_path, "commit", "-q", "-m", "Describe the change", "-m", "Workspace: D" + r":\private\project")
    git(tmp_path, "rm", "-q", "notes.md")
    git(tmp_path, "commit", "-q", "-m", "Remove local notes")
    found = rc.history_violations(tmp_path)
    assert sum("absolute Windows drive path" in item for item in found) == 2
    assert all("private" not in item for item in found)

