# `tools/fetch_textbooks.py`

Manifest-driven downloader for `context/gis_textbooks/`. Stdlib only (urllib, zipfile).

## CLI
```
python3 tools/fetch_textbooks.py [--manifest tools/textbooks.json] [--dest context/gis_textbooks]
                                 [--status-csv data/textbooks_status.csv] [--only ID]... [--force]
                                 [--status] [--pause 1.0]
```
Exit codes: 0 means OK, 1 means at least one download failed (the others still run), 2 means a bad manifest or an unknown `--only` id.

## Manifest (`tools/textbooks.json`)
One object per book: `id, title, authors, year, topic, license, landing, method, file` plus
method-specific keys. `file` is relative to `--dest`.

| method | keys | written as | check |
|---|---|---|---|
| `pdf` | `url` | `file` (a PDF) | first bytes `%PDF-` |
| `html` | `pages` (list) | `file/NN-<basename>.html` | each page starts like HTML |
| `zip` | `url`, `members` (name endings to keep) | `file/<member path>` | `safe_members` (below) |
| `manual` | `why_manual` | the user saves `file` by hand | only presence is checked |
| `unavailable` | `why_manual` | n/a | n/a |

Validation in `load_manifest`: method in `METHODS`; unique `id` and `file`; `file` relative with no `..` or
backslashes; all URLs `https://`; `html` needs `pages`; `zip` needs `members`.

## Safety
- **Atomic installs:** each book is downloaded into a `TemporaryDirectory`, checked, then moved into
  place. A failed re-fetch (`--force`) leaves the existing copy alone, and a failed multi-page HTML
  book leaves no partial folder.
- **Size limits:** `MAX_DOWNLOAD_BYTES` (300 MB) is enforced while streaming. Zip members are capped at
  `MAX_MEMBER_BYTES` (20 MB, checked on both the declared and the actual size) and
  `MAX_TOTAL_EXTRACT_BYTES` (200 MB).
- **Zip slip:** members with absolute paths, `..`, or a drive letter are rejected before anything is
  written. Only allow-listed endings are extracted (the web-mapping workbook keeps `.md`, dropping JS
  and images).
- **No execution:** nothing downloaded is imported, run or unpacked beyond the checks above.
- **Politeness:** sequential requests with a `--pause` between them and an honest `User-Agent`. Sites that answer
  403 to automated clients (Pressbooks, Springer/OAPEN, PDXScholar) are `manual`; the tool does not try
  to get around them.

## Outputs
- `data/textbooks_status.csv`: `id, title, authors, year, topic, license, method, status, file, bytes,
  sha256, checked_at, source, note`. Statuses: `downloaded`, `present`, `missing`, `missing (manual)`,
  `failed`, `unavailable`. For folders, `sha256` is a hash over sorted relative paths and contents.
- The status block in `context/gis_textbooks/catalog.md` (`CATALOG_NAME`), between the `TEXTBOOK STATUS` markers, is
  replaced through `crawl_context.replace_block(..., BEGIN, END)`.

## Tests
`tests/test_fetch_textbooks.py` (26 tests) monkeypatches `fetch_textbooks.download`, so nothing goes online.
It covers every method, the catalog block, idempotency, `--force`/`--only`/`--status`, manual files being
picked up, HTML served as a "PDF", partial failure isolation, keeping the good copy after a failed re-fetch,
zip slip (4 path forms), macOS `__MACOSX`/`._*` junk skipped, oversized and empty zips, a non-zip, manifest validation (paths, http, `file://`,
methods, duplicates), the real manifest, and the streaming size limit.

## Results on 2026-12-08
11 of 19 books were fetched (~380 MB): 8 PDFs and 3 HTML books (`gis-commons` comes from giscommons.org, because the
LibreTexts page-PDF endpoint returns only the 4-page TOC and its full-book server no longer resolves).
The web-mapping workbook was saved as 16 markdown files. *Mapping for a Sustainable World* now comes from the UN Digital
Library, because the bit.ly target host (`unsalb.org`) no longer resolves.
