"""Documentation checks (tools/check_docs.py): links, anchors, backticked paths and the docs index."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_docs  # noqa: E402


def test_repository_documentation_is_consistent():
    assert check_docs.problems() == []


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    """Write the files into a fresh Git repository at `tmp_path` and stage them."""
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    return tmp_path


BASE = {
    "README.md": "# Project\n[Docs](docs/README.md)\n",
    "docs/README.md": "# Docs\n[Guide](user-guide.md) [Start](getting-started.md#install)\n",
    "docs/user-guide.md": "# Guide\n![Pitch](images/pitch.png)\n",
    "docs/getting-started.md": "# Start\n\n## Install\nRun `scripts/pipeline/run.py`.\n",
    "docs/images/pitch.png": "png",
    "scripts/pipeline/run.py": "\n",
}


def test_a_consistent_tree_has_no_problems(tmp_path):
    assert check_docs.problems(_repo(tmp_path, BASE)) == []


def test_broken_links_and_missing_anchors_are_reported(tmp_path):
    files = dict(BASE)
    files["docs/user-guide.md"] = "# Guide\n[Gone](gone.md) [Start](getting-started.md#missing)\n"
    found = check_docs.problems(_repo(tmp_path, files))
    assert "docs/user-guide.md: broken link -> gone.md" in found
    assert "docs/user-guide.md: missing anchor -> getting-started.md#missing" in found


def test_links_inside_code_blocks_are_not_checked(tmp_path):
    files = dict(BASE)
    files["docs/user-guide.md"] = "# Guide\n```\n[Gone](gone.md)\n```\n"
    assert check_docs.problems(_repo(tmp_path, files)) == []


def test_missing_backticked_paths_are_reported_but_outputs_are_not(tmp_path):
    files = dict(BASE)
    files["docs/getting-started.md"] = "# Start\n\n## Install\n`scripts/gone.py` and `outputs/reports/x.json`\n"
    expected = ["docs/getting-started.md: path does not exist -> scripts/gone.py"]
    assert check_docs.problems(_repo(tmp_path, files)) == expected


def test_every_docs_page_must_be_in_the_index(tmp_path):
    files = dict(BASE)
    files["docs/orphan.md"] = "# Orphan\n"
    assert check_docs.problems(_repo(tmp_path, files)) == ["docs/orphan.md: not linked from docs/README.md"]
