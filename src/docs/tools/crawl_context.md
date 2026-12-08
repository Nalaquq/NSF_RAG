# `tools/crawl_context.py`

Session-start inventory of `context/` (prompt.txt rule 2). Stdlib only, Python ≥ 3.10.

## CLI
```
python3 tools/crawl_context.py [--context DIR] [--knowledge FILE] [--inventory CSV] [--dry-run]
                               [--skip-links-under FOLDER]...
```
Defaults: `context/`, `context/knowledge.md`, `data/context_inventory.csv`. Exit 0 on success, 2 if the
context dir is missing.

## Pipeline
| Step | Function | Notes |
|---|---|---|
| Walk | `crawl(context_dir, exclude)` | `os.walk(followlinks=False)`, sorted for deterministic output; skips dot-files, `~$*`, `*:Zone.Identifier`, symlinks and the `exclude` set (the inventory and knowledge file, so the tool doesn't diff its own output). |
| Classify | `classify(path) -> (kind, ext, sniffed)` | Extension map `KIND_BY_EXT` wins; otherwise magic bytes (`%PDF`, `PK\x03\x04`, OLE2 `D0CF11E0…`, PNG, JPEG). Suffixes with spaces or more than 8 chars are treated as no extension (`foo.pdf (returned by …)`). |
| Hash | `sha256_of` | Streams 1 MiB blocks. The hash drives change detection and duplicate grouping, and will become the ingest key. |
| URLs | `extract_urls` | Only for kinds `text`/`markdown`/`csv` and files ≤ 2 MB; trailing `.,;:!?*` is stripped and results are deduped in order. Files under `skip_links_under` folders (default `DEFAULT_SKIP_LINKS_UNDER = ("gis_textbooks",)`) are listed but not scanned, because the web-mapping workbook alone added 260 library links. |
| Diff | `load_inventory` + `diff` | The previous CSV is read as `{path: sha256}`. A missing or malformed CSV counts as a first run. |
| Render | `render_block` | Markdown between `BEGIN_MARKER`/`END_MARKER`: per-folder table, changes (capped at 40 per list), odd extensions, duplicate groups, links. |
| Write | `write_inventory`, `replace_block`, `atomic_write` | Writes go to a temp file followed by `os.replace`. `replace_block(doc, block, begin, end)` swaps only the marked region (or appends it) and raises `ValueError` if just one marker exists. It is reused by `fetch_textbooks.py` with its own markers. |

## Inventory CSV schema
`path, top_folder, kind, extension, sniffed, size_bytes, modified_utc, sha256, url_count`
(`FileRecord` dataclass; `path` is POSIX and relative to the context dir).

## Tests
`tests/test_crawl_context.py` (18 tests, ~0.1 s, all in `tmp_path`): classification and magic-byte
sniffing, skip rules, symlink escape, URL cleaning, duplicate grouping, marker replacement keeping
hand-written text, lone-marker refusal, pipe escaping, an end-to-end run, change detection (new,
changed, removed), dry run writing nothing, a missing context dir, a corrupt previous inventory, and skipped link folders (function and CLI default).

## Known limits
- URLs are not extracted from PDF/DOCX/MSG; that belongs to the ingest step, which already parses those formats.
- `.msg` files are classified but not opened.
- Full re-hash every run (~400 MB takes about a second). Switch to mtime+size caching if `context/` grows to many GB.
- The "Removed" list in `knowledge.md` names the files that left `context/`. After moving sensitive files
  out, run the crawler a second time so their names leave `knowledge.md` (it then reports "No changes").
