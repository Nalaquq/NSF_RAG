"""Tests for tools/fetch_textbooks.py. The network is replaced by a fake; nothing goes online."""
import csv
import io
import json
import zipfile

import pytest

import fetch_textbooks as ft

PDF = b"%PDF-1.7\nfake book\n"
HTML = b"<!DOCTYPE html><html><body>chapter</body></html>"


def zip_bytes(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


BOOKS = [
    {"id": "pdf-book", "title": "A PDF Book", "authors": "A", "year": 2020, "topic": "GIS", "license": "CC BY 4.0",
     "landing": "https://example.org/a", "method": "pdf", "url": "https://example.org/a.pdf", "file": "a.pdf"},
    {"id": "web-book", "title": "A | Web Book", "authors": "B", "year": 2021, "topic": "GIS", "license": "CC BY-SA",
     "landing": "https://example.org/b", "method": "html", "file": "web-book",
     "pages": ["https://example.org/b/ch1.htm", "https://example.org/b/ch2"]},
    {"id": "zip-book", "title": "Zip Book", "authors": "C", "year": 2022, "topic": "Web maps", "license": "CC BY",
     "landing": "https://example.org/c", "method": "zip", "url": "https://example.org/c.zip", "members": [".md"],
     "file": "zip-book"},
    {"id": "manual-book", "title": "Manual Book", "authors": "D", "year": 2023, "topic": "GIS", "license": "CC BY-NC",
     "landing": "https://example.org/d", "method": "manual", "file": "manual/d.pdf", "why_manual": "403 to bots"},
    {"id": "gone-book", "title": "Gone Book", "authors": "E", "year": 2010, "topic": "GNSS", "license": "CC BY-NC-SA",
     "landing": "https://example.org/e", "method": "unavailable", "why_manual": "404"},
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    responses = {
        "https://example.org/a.pdf": PDF,
        "https://example.org/b/ch1.htm": HTML,
        "https://example.org/b/ch2": HTML,
        "https://example.org/c.zip": zip_bytes({"repo/README.md": "# hi", "repo/ch1/readme.md": "text",
                                                "repo/script.js": "alert(1)", "repo/img.png": "x"}),
    }
    calls = []

    def fake_download(url, dest, max_bytes=ft.MAX_DOWNLOAD_BYTES):
        calls.append(url)
        if url not in responses:
            raise ft.FetchError("HTTP 404 from example.org")
        dest.write_bytes(responses[url])
        return "application/octet-stream"

    monkeypatch.setattr(ft, "download", fake_download)
    manifest = tmp_path / "textbooks.json"
    manifest.write_text(json.dumps({"books": BOOKS}))
    dest = tmp_path / "context" / "gis_textbooks"
    dest.mkdir(parents=True)
    (dest / ft.CATALOG_NAME).write_text("# Textbooks\n\nHand-written intro.\n")
    return {"manifest": manifest, "dest": dest, "status": tmp_path / "data" / "status.csv",
            "responses": responses, "calls": calls, "tmp": tmp_path}


def run(env, *extra):
    return ft.main(["--manifest", str(env["manifest"]), "--dest", str(env["dest"]),
                    "--status-csv", str(env["status"]), "--pause", "0", *extra])


def statuses(env):
    with env["status"].open(newline="") as fh:
        return {r["id"]: r for r in csv.DictReader(fh)}


def write_manifest(env, books):
    env["manifest"].write_text(json.dumps({"books": books}))


# --- happy path ---------------------------------------------------------------------------

def test_fetches_each_method_and_reports(env):
    assert run(env) == 0
    d = env["dest"]
    assert (d / "a.pdf").read_bytes() == PDF
    assert sorted(p.name for p in (d / "web-book").iterdir()) == ["01-ch1.htm", "02-ch2.html"]
    kept = sorted(p.relative_to(d / "zip-book").as_posix() for p in (d / "zip-book").rglob("*") if p.is_file())
    assert kept == ["repo/README.md", "repo/ch1/readme.md"]          # .js and .png are not kept
    s = statuses(env)
    assert {k: v["status"] for k, v in s.items()} == {
        "pdf-book": "downloaded", "web-book": "downloaded", "zip-book": "downloaded",
        "manual-book": "missing (manual)", "gone-book": "unavailable"}
    assert len(s["pdf-book"]["sha256"]) == 64 and s["pdf-book"]["license"] == "CC BY 4.0"


def test_readme_block_keeps_hand_text_and_lists_manual_steps(env):
    run(env)
    text = (env["dest"] / ft.CATALOG_NAME).read_text()
    assert text.startswith("# Textbooks\n\nHand-written intro.\n")
    assert "**3 of 5**" in text
    assert "A \\| Web Book" in text                                 # pipes escaped in the table
    assert "save as `context/gis_textbooks/manual/d.pdf`" in text
    assert "### Not available" in text and "Gone Book" in text
    run(env)
    assert (env["dest"] / ft.CATALOG_NAME).read_text().count(ft.BEGIN) == 1
    assert not (env["dest"] / "README.md").exists()


def test_second_run_downloads_nothing(env):
    run(env)
    env["calls"].clear()
    assert run(env) == 0
    assert env["calls"] == []
    assert statuses(env)["pdf-book"]["status"] == "present"


def test_force_and_only_redownload_one_book(env):
    run(env)
    env["calls"].clear()
    assert run(env, "--only", "pdf-book", "--force") == 0
    assert env["calls"] == ["https://example.org/a.pdf"]


def test_status_mode_never_downloads(env):
    assert run(env, "--status") == 0
    assert env["calls"] == []
    assert statuses(env)["pdf-book"]["status"] == "missing"


def test_manual_file_is_recognised_once_added(env):
    (env["dest"] / "manual").mkdir()
    (env["dest"] / "manual" / "d.pdf").write_bytes(PDF)
    run(env, "--status")
    assert statuses(env)["manual-book"]["status"] == "present"


# --- failures and safety ------------------------------------------------------------------

def test_html_error_page_is_not_saved_as_pdf(env):
    env["responses"]["https://example.org/a.pdf"] = b"<html>Access denied</html>"
    assert run(env, "--only", "pdf-book") == 1
    assert not (env["dest"] / "a.pdf").exists()
    s = statuses(env)["pdf-book"]
    assert s["status"] == "failed" and "did not return a PDF" in s["note"]


def test_one_failure_does_not_stop_the_others(env):
    del env["responses"]["https://example.org/b/ch2"]
    assert run(env) == 1
    s = statuses(env)
    assert s["web-book"]["status"] == "failed"
    assert not (env["dest"] / "web-book").exists()                 # no half-downloaded book
    assert s["pdf-book"]["status"] == s["zip-book"]["status"] == "downloaded"


def test_failed_refetch_keeps_the_good_copy(env):
    run(env)
    env["responses"]["https://example.org/a.pdf"] = b"garbage"
    assert run(env, "--only", "pdf-book", "--force") == 1
    assert (env["dest"] / "a.pdf").read_bytes() == PDF


@pytest.mark.parametrize("name", ["../evil.md", "/etc/evil.md", "C:/evil.md", "a/../../evil.md"])
def test_zip_slip_is_rejected(env, name):
    env["responses"]["https://example.org/c.zip"] = zip_bytes({name: "pwned"})
    assert run(env, "--only", "zip-book") == 1
    assert "escapes the folder" in statuses(env)["zip-book"]["note"]
    assert not list(env["tmp"].rglob("evil.md"))


def test_oversized_zip_member_is_rejected(env, monkeypatch):
    monkeypatch.setattr(ft, "MAX_MEMBER_BYTES", 10)
    env["responses"]["https://example.org/c.zip"] = zip_bytes({"big.md": "x" * 100})
    assert run(env, "--only", "zip-book") == 1
    assert "too large" in statuses(env)["zip-book"]["note"]


def test_zip_without_wanted_members_fails(env):
    env["responses"]["https://example.org/c.zip"] = zip_bytes({"a.js": "x"})
    assert run(env, "--only", "zip-book") == 1


def test_not_a_zip_fails(env):
    env["responses"]["https://example.org/c.zip"] = b"<html>oops</html>"
    assert run(env, "--only", "zip-book") == 1
    assert "valid zip" in statuses(env)["zip-book"]["note"]


@pytest.mark.parametrize("change", [
    {"file": "../outside.pdf"},
    {"file": "/abs.pdf"},
    {"url": "http://example.org/insecure.pdf"},
    {"url": "file:///etc/passwd"},
    {"method": "ftp"},
])
def test_manifest_validation(env, change, capsys):
    write_manifest(env, [{**BOOKS[0], **change}])
    assert run(env) == 2
    assert "error:" in capsys.readouterr().err


def test_duplicate_ids_and_files_rejected(env):
    write_manifest(env, [BOOKS[0], BOOKS[0]])
    assert run(env) == 2
    write_manifest(env, [BOOKS[0], {**BOOKS[0], "id": "other"}])
    assert run(env) == 2


def test_unknown_only_id_is_an_error(env, capsys):
    assert run(env, "--only", "nope") == 2
    assert "unknown id" in capsys.readouterr().err


def test_real_manifest_is_valid():
    books = ft.load_manifest(ft.DEFAULT_MANIFEST)
    assert len(books) == 19
    assert all(b.license for b in books)
    assert {b.method for b in books} <= ft.METHODS


def test_download_enforces_size_limit(tmp_path, monkeypatch):
    class FakeResp(io.BytesIO):
        headers = {"Content-Type": "application/pdf"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(ft.urllib.request, "urlopen", lambda req, timeout: FakeResp(b"x" * (3 << 20)))
    with pytest.raises(ft.FetchError, match="refusing"):
        ft.download("https://example.org/big.pdf", tmp_path / "big", max_bytes=1 << 20)


def test_macos_resource_forks_are_skipped(env):
    env["responses"]["https://example.org/c.zip"] = zip_bytes({
        "repo/ch1.md": "text", "repo/__MACOSX/repo/._ch1.md": "\x00\x05binary", "repo/._notes.md": "\x00"})
    assert run(env, "--only", "zip-book") == 0
    kept = sorted(p.name for p in (env["dest"] / "zip-book").rglob("*") if p.is_file())
    assert kept == ["ch1.md"]
