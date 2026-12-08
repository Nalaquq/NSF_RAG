"""Check .gitignore: the corpus in context/ stays out of git, the high-level knowledge files go in.

Uses a throwaway git repository holding a copy of .gitignore, so the project itself
doesn't need to be a repository.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

COMMITTED = [
    "context/knowledge.md",
    "context/gis_textbooks/catalog.md",
    "readme.md",
    "changelog.md",
    "prompt.txt",
    "img/NSF_RAG.svg",
    "tools/textbooks.json",
    "tools/nsf_curation.json",
    "tools/crawl_context.py",
    "tests/test_gitignore.py",
    "docs/open-textbooks.md",
    "src/docs/architecture.md",
    ".env.example",
    "src/prompts/web_instructions.md",
    "tools/review_web_pages.py",
]
IGNORED = [
    "context/Stork_Thesis.pdf",
    "context/NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt",
    "context/NSF CIVIC (Univ of Arkansas)/UA2025-468 Phase 1 (closed)/6 Proposal and Budget/x.pdf",
    "context/gis_textbooks/knudby-remote-sensing.pdf",
    "context/gis_textbooks/manual/wustl-digital-cartography.pdf",
    "context/gis_textbooks/gis-commons/01-introduction-concepts.html",
    "context/gis_textbooks/uw-web-mapping-workbook/uwcartlab-webmapping-eab1b41/README.md",
    "context/new_folder/new_report.pdf",
    "context/README.md",
    "data/context_inventory.csv",
    "data/vectors.parquet",
    ".venv/bin/python",
    "tools/__pycache__/crawl_context.cpython-310.pyc",
    ".env",
    ".env.local",
    "data/web/pending/abc123def456.json",
    "context/web/some-page-abc123def456.md",
]


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    d = tmp_path_factory.mktemp("repo")
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    shutil.copy(ROOT / ".gitignore", d / ".gitignore")
    for rel in COMMITTED + IGNORED:
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    return d


def ignored(repo, rel):
    r = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", "--", rel])
    return r.returncode == 0


@pytest.mark.parametrize("rel", COMMITTED)
def test_kept_in_git(repo, rel):
    assert not ignored(repo, rel), f"{rel} should be committed"


@pytest.mark.parametrize("rel", IGNORED)
def test_ignored_by_git(repo, rel):
    assert ignored(repo, rel), f"{rel} should be ignored"


def test_git_add_all_picks_up_only_knowledge_files_from_context(repo):
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    staged = subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--name-only"],
                            check=True, capture_output=True, text=True).stdout.split("\n")
    assert sorted(s for s in staged if s.startswith("context/")) == [
        "context/gis_textbooks/catalog.md", "context/knowledge.md"]
