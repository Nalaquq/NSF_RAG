# The agent (`src/nsf_agent/`)

| Module | Role |
|---|---|
| `config.py` | All settings; each can be overridden with an environment variable |
| `extract.py` | File → `(title, [(page or None, text)])` for PDF (per page), HTML, MD and TXT; citation titles |
| `ingest.py` | `context/` → `data/vectors.parquet` (incremental by SHA-256) |
| `store.py` | Loads the Parquet file into a NumPy matrix; cosine search with a score floor, per-file cap, and exclusions |
| `agent.py` | Retrieval, system-prompt assembly, the tool registry and the tool-calling loop, and the Sources footer |
| `web.py` | Internet search and page reading, cost guards, address safety, review queue (see [web.md](web.md)) |
| `server.py` | FastAPI: `/v1/models`, `/v1/chat/completions` (SSE and JSON), `/search`, `/reload`, `/health` (includes web status) |

## Ingest
- `find_files` walks `context/` without following symlinks, skips dot-files, `~$*`, `:Zone.Identifier` and
  `__MACOSX/`, and indexes the suffixes in `INGEST_SUFFIXES` (others are reported).
- Extraction:
  - **PDF:** one section per page, so citations keep page numbers. Generic metadata titles ("…Final", "Microsoft Word - …",
    file names) fall back to the file name.
  - **HTML:** a stack-based `HTMLParser` drops scripts, forms, `<nav>`/`<header>`/`<footer>`/`<aside>`, and
    elements whose class/id/role marks them as nav, sidebar, header, footer, menu, breadcrumb or widget. It prefers
    `<main>`/`<article>` when present, and falls back to cp1252 for old pages.
  - **MD/TXT:** the `AUTO-INVENTORY` and `TEXTBOOK STATUS` blocks our tools write are removed.
- Titles: textbook files and folders take their title from `tools/textbooks.json` (plus the chapter heading for
  HTML books).
- Chunking: 1,200-character windows with 200 of overlap, broken on whitespace; fragments of 40 characters or
  fewer are dropped. Chunk id = `sha1(file_sha256:page:i)[:16]`.
- Embedding: `nomic-embed-text` through Ollama `/api/embed`, with the `search_document:` prefix, L2-normalised,
  in batches of 32.
- Incremental: rows of unchanged files (same SHA-256) are reused, changed and new files are embedded, and rows of deleted
  files disappear. Identical copies are indexed once. Changing `EMBED_MODEL` forces a rebuild. Writes go to `.tmp`
  and then `replace`.
- 2026-12-08: 40 files → 6,133 chunks, 20 MB, ~90 s on the RTX A4000 Laptop GPU.

## Request flow (`agent.prepare` → `agent.run`)
1. Messages are normalised (string or parts). `<memory_context>` blocks from Open WebUI Memory are cut out of
   the user text and become an "About this user" section that is never cited.
2. `### Task:` requests (Open WebUI titles and tags) pass straight to the LLM: no retrieval, no tools, no footer.
3. Retrieval: query = the last user message (plus the previous one if it has fewer than 8 words), giving `TOP_K` hits
   with score ≥ `MIN_SCORE` and at most `MAX_CHUNKS_PER_DOC` per file.
4. System prompt = `system_prompt.md` + `tool_instructions.md` (if tools are on) + memory + question + numbered
   excerpts. Both files are re-read on every request. Any Open WebUI system prompt is appended under
   "Additional instructions".
5. Loop (≤ `MAX_TOOL_ROUNDS` = 3 rounds with tools, then one round without): stream `/api/chat` from Ollama with
   `tools=[search_documents]`, `temperature=TEMPERATURE` (0.2 unless the request sets one) and
   `num_ctx=NUM_CTX`.
   - In rounds where tools are offered, text is held back: if the round ends in a tool call, the draft is
     dropped (otherwise users saw a draft and then a second answer); if not, it is sent in full.
   - Each tool call runs through `run_tool`. `search_documents` excludes chunks already shown, appends its hits so
     numbering continues ([7], [8]…), and yields an italic activity note (`SHOW_TOOL_ACTIVITY`). Unknown tools or
     bad arguments return an error string to the model instead of raising.
6. The Sources footer (`APPEND_SOURCES`) groups hits by (title, file, page).

Errors: a non-200 response from Ollama or a connection failure becomes a bracketed message in the chat. A missing
vector DB lets the server start anyway (`/health` shows `ok: false`, and chat explains how to build it).

## Adding a tool
Add its JSON schema to `TOOLS` in `agent.py`, handle its name in `run_tool` (return `(result_for_model,
note_for_user)`), mention it in `src/prompts/tool_instructions.md`, and add tests with the `FakeOllama` script
in `tests/test_agent.py` (e.g. `{"tool": "my_tool", "args": {...}}`).

## Tests
`tests/test_agent.py` (27 tests) uses no GPU, no models and no corpus: `FakeOllama` (httpx `MockTransport`) plus a
4-row Parquet file. It covers:
- HTML furniture removal (tag- and class-based), `<main>` preference, generated-block stripping, generic titles,
  manifest titles, chunk overlap, file discovery (junk and symlinks), and an ingest dry run.
- Search ranking, the floor, the per-file cap and exclusions; the missing-DB error.
- Prompts re-read live; the Sources footer; memory splitting.
- Answers with and without tools; tool numbering; the round cap (the last round gets no tools); unknown tools and
  bad arguments; tools off; Open WebUI tasks; keeping the Open WebUI system prompt; Ollama errors.
- `/v1/models`, `/health`, 400s, API key, a missing DB, and a draft before a tool call being hidden.

## Measured (2026-12-08)
Retrieval on the real DB: 15 on-topic questions had a top score of 0.731–0.846, and 8 off-topic ones 0.570–0.667, so
`MIN_SCORE` = 0.70. Live answers take 2–15 s each with `qwen2.5:7b`. Quality notes are in the changelog (0.4.0).
