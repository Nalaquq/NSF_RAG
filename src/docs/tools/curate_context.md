# `tools/curate_context.py`

Allow-list curation of one folder under `context/`. Needs PyMuPDF (`.venv`) only for page extraction.

## CLI
```
.venv/bin/python tools/curate_context.py [--rules tools/nsf_curation.json] [--context context] [--apply]
```
It runs as a dry run by default (prints the plan). Exit code is 0 on success, 2 on any `CurationError` (bad rules,
missing source, archive clash, page range past the end, archive inside context).

## Rules (`tools/nsf_curation.json`)
```json
{"folder": "NSF CIVIC (Univ of Arkansas)", "archive_dir": "~/nsf_rag_archive",
 "keep": ["rel/path.txt", ...],
 "extract": [{"source": "rel/full.pdf", "output": "rel/science.pdf", "pages": [[4,4],[6,16]], "sections": "..."}],
 "notes": {"rel/path": "reason written to the log"}}
```
All paths are relative to `context/<folder>`. Absolute paths and `..` are rejected (`_safe_rel`). Page ranges
are 1-based and inclusive, validated (`a >= 1`, `b >= a`, non-empty), and checked against the real page count
before anything is written. `archive_dir` must be absolute (or start with `~`) and outside `context/`.

## Algorithm
1. `make_plan`: list every file (no symlink following). An extract whose `output` already exists counts as
   done; otherwise its `source` must exist. `moves` = every file not in `keep` ∪ extract outputs.
2. `apply`: refuse if any move destination already exists in the archive (checked up front, so nothing changes),
   run the extracts (PyMuPDF `insert_pdf`, save to `.tmp`, then `os.replace`), then move each file with
   `shutil.move`, comparing SHA-256 before and after. Append rows to
   `<archive>/<folder>/_curation_log.csv` (`time, action, path, destination, sha256, reason`), then remove
   empty directories.
3. Running it again is a no-op. A file added to the folder later is moved on the next `--apply`.

## 2026-12-08 run
2 extracts (Phase 1: pp. 4, 6-16, 25-28, 117-118 → 18 pages; Phase 2: pp. 3, 5-23, 38-41, 114-115 → 26
pages), 3 kept, 218 moved to `~/nsf_rag_archive/NSF CIVIC (Univ of Arkansas)/`, 36 empty directories removed.
The page ranges were chosen by reading the first line of every page (cover sheets, budgets, biosketches,
C&P support, COA tables, letters and the mentoring plan were dropped).

## Tests
`tests/test_curate_context.py` (18 tests, synthetic PDFs): the dry run changes nothing; apply keeps, extracts
(page text checked) and moves byte-identical files; files outside the folder are untouched; empty dirs are removed;
the log carries reasons; a second run is a no-op; late files are moved; an archive clash aborts with no changes;
path traversal is rejected (4 forms); an archive inside context is rejected; bad and past-the-end page ranges are
caught; a missing source and malformed JSON fail; and the real rules file is valid.
