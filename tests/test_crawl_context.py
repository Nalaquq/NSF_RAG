"""Tests for tools/crawl_context.py. All use a throwaway folder; the real context/ is never touched."""
import csv
import os

import pytest

import crawl_context as cc

PDF_BYTES = b"%PDF-1.4\n%fake\n"


@pytest.fixture
def ctx(tmp_path):
    """A small fake context folder plus output paths outside it."""
    c = tmp_path / "context"
    (c / "Grants" / "emails").mkdir(parents=True)
    (c / "notes.txt").write_text("See https://docs.openwebui.com/. And (https://parquet.apache.org/docs/), twice: https://docs.openwebui.com/\n")
    (c / "Grants" / "proposal.pdf").write_bytes(PDF_BYTES)
    (c / "Grants" / "per diem for phase 1").write_bytes(PDF_BYTES + b"x")       # no extension
    (c / "Grants" / "copy of proposal.pdf").write_bytes(PDF_BYTES)              # identical copy
    (c / "Grants" / "emails" / "hello.msg").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest")
    (c / ".hidden.txt").write_text("http://secret.example")                    # skipped
    (c / "Grants" / "~$lock.docx").write_bytes(b"lock")                         # skipped
    (c / "notes.txt:Zone.Identifier").write_text("[ZoneTransfer]")             # skipped
    knowledge = c / "knowledge.md"
    knowledge.write_text("# Knowledge\n\n1. Hand-written fact.\n")
    return {"context": c, "knowledge": knowledge, "inventory": tmp_path / "data" / "inv.csv"}


def run(ctx, *extra):
    return cc.main(["--context", str(ctx["context"]), "--knowledge", str(ctx["knowledge"]),
                    "--inventory", str(ctx["inventory"]), *extra])


def read_inventory(path):
    with path.open(newline="", encoding="utf-8") as fh:
        return {row["path"]: row for row in csv.DictReader(fh)}


# --- classification -------------------------------------------------------------------------

def test_kind_from_extension_and_magic(ctx):
    g = ctx["context"] / "Grants"
    assert cc.classify(g / "proposal.pdf")[0] == "pdf"
    kind, ext, sniffed = cc.classify(g / "per diem for phase 1")
    assert (kind, ext, sniffed) == ("pdf", "", "pdf")
    assert cc.classify(g / "emails" / "hello.msg")[0] == "email"


def test_fake_extension_with_spaces_is_ignored(tmp_path):
    p = tmp_path / "2025 Subaward.pdf (returned by Lynn)"
    p.write_bytes(PDF_BYTES)
    assert cc.classify(p) == ("pdf", "", "pdf")


def test_unknown_file_is_unknown(tmp_path):
    p = tmp_path / "mystery"
    p.write_bytes(b"\x00\x01\x02")
    assert cc.classify(p)[0] == "unknown"


# --- crawling ---------------------------------------------------------------------------------

def test_skips_hidden_lock_and_zone_files(ctx):
    records, _ = cc.crawl(ctx["context"], exclude={ctx["knowledge"]})
    paths = {r.path for r in records}
    assert paths == {"notes.txt", "Grants/proposal.pdf", "Grants/per diem for phase 1",
                     "Grants/copy of proposal.pdf", "Grants/emails/hello.msg"}


def test_does_not_follow_symlinks(ctx, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("https://should-not-appear.example")
    try:
        os.symlink(outside, ctx["context"] / "linkdir")
        os.symlink(outside / "secret.txt", ctx["context"] / "link.txt")
    except OSError:
        pytest.skip("symlinks not supported here")
    records, urls = cc.crawl(ctx["context"])
    assert not any("secret" in r.path or "link" in r.path for r in records)
    assert not any("should-not-appear" in u for us in urls.values() for u in us)


def test_url_extraction_dedupes_and_strips_punctuation(ctx):
    urls = cc.extract_urls(ctx["context"] / "notes.txt")
    assert urls == ["https://docs.openwebui.com/", "https://parquet.apache.org/docs/"]


def test_binary_files_are_not_scanned_for_urls(ctx):
    _, urls = cc.crawl(ctx["context"])
    assert set(urls) == {"notes.txt"}


def test_duplicates_are_grouped(ctx):
    records, _ = cc.crawl(ctx["context"])
    assert cc.duplicate_groups(records) == [["Grants/copy of proposal.pdf", "Grants/proposal.pdf"]]


# --- knowledge.md block -------------------------------------------------------------------------

def test_replace_block_appends_then_replaces_and_keeps_hand_text():
    doc = "# Knowledge\n\n1. Fact.\n"
    first = cc.replace_block(doc, f"{cc.BEGIN_MARKER}\nA\n{cc.END_MARKER}\n")
    assert first.startswith(doc) and "A" in first
    second = cc.replace_block(first + "\nTrailing note.\n", f"{cc.BEGIN_MARKER}\nB\n{cc.END_MARKER}\n")
    assert "\nA\n" not in second and "\nB\n" in second
    assert second.startswith(doc) and second.endswith("Trailing note.\n")
    assert second.count(cc.BEGIN_MARKER) == 1


def test_replace_block_refuses_a_lone_marker():
    with pytest.raises(ValueError):
        cc.replace_block(f"# K\n{cc.BEGIN_MARKER}\nno end\n", "x")


def test_markdown_table_escapes_pipes(tmp_path):
    c = tmp_path / "c"
    (c / "a|b").mkdir(parents=True)
    (c / "a|b" / "f.txt").write_text("hi")
    records, urls = cc.crawl(c)
    block = cc.render_block(records, urls, cc.diff({}, records), True, "now")
    assert "| a\\|b |" in block


# --- end to end ---------------------------------------------------------------------------------

def test_main_writes_inventory_and_updates_knowledge(ctx):
    assert run(ctx) == 0
    inv = read_inventory(ctx["inventory"])
    assert len(inv) == 5 and "knowledge.md" not in inv
    assert inv["Grants/per diem for phase 1"]["kind"] == "pdf"
    text = ctx["knowledge"].read_text()
    assert text.startswith("# Knowledge\n\n1. Hand-written fact.\n")
    assert "**5 files**" in text and "First crawl" in text
    assert "https://parquet.apache.org/docs/" in text


def test_second_run_is_stable_and_reports_changes(ctx):
    run(ctx)
    run(ctx)
    text = ctx["knowledge"].read_text()
    assert text.count(cc.BEGIN_MARKER) == 1 and "No changes." in text

    (ctx["context"] / "new.md").write_text("new https://example.org/x")
    (ctx["context"] / "Grants" / "proposal.pdf").write_bytes(PDF_BYTES + b"edited")
    (ctx["context"] / "Grants" / "emails" / "hello.msg").unlink()
    run(ctx)
    text = ctx["knowledge"].read_text()
    assert "**New (1)**" in text and "`new.md`" in text
    assert "**Changed (1)**" in text and "`Grants/proposal.pdf`" in text
    assert "**Removed (1)**" in text and "`Grants/emails/hello.msg`" in text


def test_dry_run_writes_nothing(ctx, capsys):
    before = ctx["knowledge"].read_text()
    assert run(ctx, "--dry-run") == 0
    assert ctx["knowledge"].read_text() == before
    assert not ctx["inventory"].exists()
    assert cc.BEGIN_MARKER in capsys.readouterr().out


def test_missing_context_folder_is_an_error(tmp_path, capsys):
    assert cc.main(["--context", str(tmp_path / "nope")]) == 2
    assert "not found" in capsys.readouterr().err


def test_corrupt_previous_inventory_is_treated_as_first_run(ctx):
    ctx["inventory"].parent.mkdir(parents=True)
    ctx["inventory"].write_text("garbage,without\nexpected,columns\n")
    assert run(ctx) == 0
    assert "First crawl" in ctx["knowledge"].read_text()


def test_links_under_skipped_folders_are_not_collected(ctx):
    book = ctx["context"] / "gis_textbooks" / "workbook"
    book.mkdir(parents=True)
    (book / "ch1.md").write_text("see https://api.jquery.com/")
    records, urls = cc.crawl(ctx["context"], skip_links_under=("gis_textbooks",))
    assert "gis_textbooks/workbook/ch1.md" in {r.path for r in records}     # still listed
    assert not any("jquery" in u for us in urls.values() for u in us)      # but not scanned
    _, urls_all = cc.crawl(ctx["context"])
    assert any("jquery" in u for us in urls_all.values() for u in us)


def test_default_cli_skips_textbook_links(ctx):
    book = ctx["context"] / "gis_textbooks"
    book.mkdir()
    (book / "README.md").write_text("https://textbook.example/x")
    run(ctx)
    assert "textbook.example" not in ctx["knowledge"].read_text()
    run(ctx, "--skip-links-under", "nothing")
    assert "textbook.example" in ctx["knowledge"].read_text()
