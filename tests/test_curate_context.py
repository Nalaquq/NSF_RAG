"""Tests for tools/curate_context.py, using synthetic folders and PDFs only."""
import csv
import json

import pymupdf
import pytest

import curate_context as cur

FOLDER = "Grant"


def make_pdf(path, n_pages):
    doc = pymupdf.open()
    for i in range(n_pages):
        doc.new_page().insert_text((72, 72), f"PAGE-{i + 1}")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    doc.close()


def pdf_pages_text(path):
    with pymupdf.open(path) as doc:
        return [p.get_text().strip() for p in doc]


@pytest.fixture
def env(tmp_path):
    context = tmp_path / "context"
    g = context / FOLDER
    make_pdf(g / "proposal" / "full.pdf", 10)
    (g / "notes").mkdir(parents=True)
    (g / "notes" / "field.txt").write_text("GPS base station notes")
    (g / "emails").mkdir()
    (g / "emails" / "invoice.msg").write_bytes(b"\xd0\xcf\x11\xe0 secret bank details")
    (g / "budget.xlsx").write_bytes(b"PK\x03\x04 budget")
    (context / "other.pdf").write_bytes(b"%PDF outside the curated folder")
    archive = tmp_path / "archive"
    rules = {
        "folder": FOLDER,
        "archive_dir": str(archive),
        "keep": ["notes/field.txt"],
        "extract": [{"source": "proposal/full.pdf", "output": "proposal/science.pdf",
                     "pages": [[2, 3], [9, 9]], "sections": "summary + DMP"}],
        "notes": {"emails/invoice.msg": "billing email"},
    }
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(json.dumps(rules))
    return {"context": context, "folder": g, "archive": archive / FOLDER, "rules": rules_path, "raw": rules}


def run(env, *extra):
    return cur.main(["--rules", str(env["rules"]), "--context", str(env["context"]), *extra])


def write_rules(env, **changes):
    env["rules"].write_text(json.dumps({**env["raw"], **changes}))


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_dry_run_changes_nothing(env, capsys):
    before = snapshot(env["context"])
    assert run(env) == 0
    assert snapshot(env["context"]) == before
    assert not env["archive"].exists()
    out = capsys.readouterr().out
    assert "MOVE TO ARCHIVE (3)" in out and "Dry run" in out


def test_apply_keeps_extracts_and_moves(env):
    original = snapshot(env["folder"])
    assert run(env, "--apply") == 0
    remaining = sorted(p.relative_to(env["folder"]).as_posix() for p in env["folder"].rglob("*") if p.is_file())
    assert remaining == ["notes/field.txt", "proposal/science.pdf"]
    assert pdf_pages_text(env["folder"] / "proposal" / "science.pdf") == ["PAGE-2", "PAGE-3", "PAGE-9"]
    # every moved file arrives byte-identical, at the same sub-path
    for rel in ("proposal/full.pdf", "emails/invoice.msg", "budget.xlsx"):
        assert (env["archive"] / rel).read_bytes() == original[rel]
    # files outside the curated folder are untouched
    assert (env["context"] / "other.pdf").exists()
    # emptied directories are removed
    assert not (env["folder"] / "emails").exists()


def test_log_records_every_action_with_reasons(env):
    run(env, "--apply")
    with (env["archive"] / cur.LOG_NAME).open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["action"] for r in rows].count("extract") == 1
    moved = {r["path"]: r for r in rows if r["action"] == "move"}
    assert set(moved) == {"proposal/full.pdf", "emails/invoice.msg", "budget.xlsx"}
    assert moved["emails/invoice.msg"]["reason"] == "billing email"
    assert moved["budget.xlsx"]["reason"] == "not scientific/technical"
    assert all(len(r["sha256"]) == 64 for r in rows)


def test_second_apply_is_a_no_op(env, capsys):
    run(env, "--apply")
    after_first = snapshot(env["context"]), snapshot(env["archive"])
    assert run(env, "--apply") == 0
    assert (snapshot(env["context"]), snapshot(env["archive"])) == after_first
    assert "1 already done" in capsys.readouterr().out


def test_new_file_after_curation_is_moved_next_time(env):
    run(env, "--apply")
    (env["folder"] / "late receipt.pdf").write_bytes(b"%PDF receipt")
    run(env, "--apply")
    assert (env["archive"] / "late receipt.pdf").exists()
    assert not (env["folder"] / "late receipt.pdf").exists()


def test_refuses_to_overwrite_archive_and_changes_nothing(env, capsys):
    env["archive"].mkdir(parents=True)
    (env["archive"] / "budget.xlsx").write_bytes(b"older copy")
    before = snapshot(env["context"])
    assert run(env, "--apply") == 2
    assert snapshot(env["context"]) == before
    assert (env["archive"] / "budget.xlsx").read_bytes() == b"older copy"
    assert "already exist in the archive" in capsys.readouterr().err


@pytest.mark.parametrize("field,value", [
    ("keep", ["../../etc/passwd"]),
    ("keep", ["/etc/passwd"]),
    ("folder", "../outside"),
    ("extract", [{"source": "../x.pdf", "output": "y.pdf", "pages": [[1, 1]]}]),
])
def test_rejects_paths_that_escape_the_folder(env, field, value, capsys):
    write_rules(env, **{field: value})
    assert run(env, "--apply") == 2
    assert "relative path inside the folder" in capsys.readouterr().err


def test_rejects_archive_inside_context(env, capsys):
    write_rules(env, archive_dir=str(env["context"] / "archive"))
    assert run(env, "--apply") == 2
    assert "outside the context folder" in capsys.readouterr().err


@pytest.mark.parametrize("pages", [[[0, 2]], [[5, 3]], []])
def test_rejects_bad_page_ranges(env, pages):
    write_rules(env, extract=[{"source": "proposal/full.pdf", "output": "p/s.pdf", "pages": pages}])
    assert run(env) == 2


def test_page_range_past_end_fails_before_moving_anything(env, capsys):
    write_rules(env, extract=[{"source": "proposal/full.pdf", "output": "proposal/s.pdf", "pages": [[9, 12]]}])
    before = snapshot(env["context"])
    assert run(env, "--apply") == 2
    assert snapshot(env["context"]) == before
    assert "go past the end" in capsys.readouterr().err


def test_missing_extract_source_is_an_error(env):
    write_rules(env, extract=[{"source": "nope.pdf", "output": "s.pdf", "pages": [[1, 1]]}])
    assert run(env) == 2


def test_malformed_rules_file(env, capsys):
    env["rules"].write_text("{not json")
    assert run(env) == 2
    assert "cannot read rules" in capsys.readouterr().err


def test_real_rules_file_is_valid():
    rules = cur.load_rules(cur.DEFAULT_RULES)
    assert rules.folder == "NSF CIVIC (Univ of Arkansas)"
    assert rules.keep and rules.extracts
    assert not rules.archive_dir.resolve().is_relative_to(cur.DEFAULT_CONTEXT.resolve())
