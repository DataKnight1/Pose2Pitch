"""Documentation checks (tools/check_docs.py): links, path references, structure."""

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
    "AGENTS.md": "rules\n",
    "docs/development/AGENT_WORKFLOW.md": "# Workflow\n",
    "delivery/tasks.json": "{}\n",
    "delivery/EXECUTION_RECORD.md": "# Record\n",
    "tools/task_register.py": "\n",
    "docs/spec/adr/README.md": "| ADR | Title |\n|---|---|\n| 0001 | Clock |\n",
    "docs/spec/adr/0001-clock.md": "# ADR-0001\n",
    "docs/spec/01_RULES.md": "# Rules\n\n## Allowed data\n",
}
INDEX = (
    "# Index\n[workflow](development/AGENT_WORKFLOW.md) [rules](spec/01_RULES.md) "
    "[adr](spec/adr/README.md) [one](spec/adr/0001-clock.md)\n"
)


def test_clean_tree_passes(tmp_path):
    root = _repo(tmp_path, {**BASE, "docs/README.md": INDEX})
    assert check_docs.problems(root) == []


def test_broken_links_and_anchors_are_reported_but_code_blocks_and_urls_are_not(tmp_path):
    root = _repo(
        tmp_path,
        {
            **BASE,
            "docs/README.md": INDEX
            + (
                "[gone](spec/02_GONE.md) [anchor ok](spec/01_RULES.md#allowed-data) [bad "
                "anchor](spec/01_RULES.md#nope) "
                "[web](https://example.org/x.md) [dir](spec/adr/)\n```\n[example](not/a/file.md)\n```\n"
            ),
        },
    )
    found = "\n".join(check_docs.problems(root))
    assert "broken link -> spec/02_GONE.md" in found
    assert "missing anchor -> spec/01_RULES.md#nope" in found
    assert "allowed-data" not in found and "example.org" not in found and "not/a/file.md" not in found
    assert "spec/adr/" not in found


def test_stale_paths_are_reported_except_in_historical_records_and_ignored_files(tmp_path):
    root = _repo(
        tmp_path,
        {
            **BASE,
            "docs/README.md": INDEX,
            ".gitignore": "data/raw/*\n",
            "AGENTS.md": "see `docs/spec/99_MISSING.md` and local `data/raw/x.json`\n",
            "delivery/EXECUTION_RECORD.md": "changed `docs/audit/OLD.md`\n",
            "tools/task_register.py": "# procedure: docs/development/GONE.md\n",
        },
    )
    found = check_docs.problems(root)
    assert "AGENTS.md: stale path reference `docs/spec/99_MISSING.md`" in found
    assert "tools/task_register.py: stale path reference `docs/development/GONE.md`" in found
    assert not [p for p in found if "data/raw" in p or "EXECUTION_RECORD" in p]


def test_structure_rules(tmp_path):
    root = _repo(
        tmp_path,
        {
            **BASE,
            "docs/README.md": INDEX,
            "docs/LOOSE.md": "x\n",
            "docs/ux/A.md": "x\n",
            "docs/spec/badname.md": "x\n",
            "docs/spec/adr/0002-new.md": "x\n",
            "docs/data/UNLINKED.md": "x\n",
        },
    )
    found = "\n".join(check_docs.problems(root))
    assert "docs/LOOSE.md: documents belong in a docs/ section folder" in found
    assert "unknown docs section 'ux'" in found
    assert "docs/spec/badname.md: specification files are named" in found
    assert "docs/spec/adr/0002-new.md: missing from the ADR index" in found
    assert "docs/data/UNLINKED.md: not linked from docs/README.md" in found


def test_missing_hierarchy_and_index_are_reported(tmp_path):
    files = {k: v for k, v in BASE.items() if k != "delivery/EXECUTION_RECORD.md"}
    found = check_docs.problems(_repo(tmp_path, files))
    assert "authoritative hierarchy file missing: delivery/EXECUTION_RECORD.md" in found
    assert "docs/README.md (central documentation index) is missing" in found


def test_slug_follows_github_rules():
    assert check_docs.slug("2. Required reading order") == "2-required-reading-order"
    assert check_docs.slug("A. Inventory — `files`") == "a-inventory--files"
    assert check_docs.anchors("# T\n## Same\n## Same\n") == {"t", "same", "same-1"}


def test_wiki_pages_link_to_pages_by_name_and_to_files_by_checked_absolute_urls(tmp_path):
    repo = check_docs.REPO_URL
    root = _repo(
        tmp_path,
        {
            **BASE,
            "docs/README.md": INDEX,
            "wiki/Home.md": (
                "[ok](Getting-Started) [ok anchor](Getting-Started#install) [gone](No-Such-Page) "
                "[relative](../AGENTS.md) "
                f"[file]({repo}/blob/main/AGENTS.md) [dir]({repo}/tree/main/docs) [missing]({repo}/blob/main/GONE.md)\n"
            ),
            "wiki/Getting-Started.md": "# Getting started\n",
        },
    )
    found = "\n".join(check_docs.problems(root))
    assert "broken wiki page link -> No-Such-Page" in found
    assert "absolute" in found and "../AGENTS.md" in found
    assert "missing repository path" in found and "GONE.md" in found
    assert "-> Getting-Started" not in found and "AGENTS.md)" not in found and "tree/main/docs" not in found
