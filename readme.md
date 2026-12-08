# NSF CIVIC GIS Assistant (RAG agent)

## Why we need this
Yup'ik villages need more GIS expertise than they can find locally. Research teams, Alaska Native
corporations, and state and federal agencies are collecting more geospatial data about the
Yukon-Kuskokwim Delta than ever before: satellite imagery and SWOT water heights, drone orthomosaics and 3D
models, differential-GPS surveys and digitized ANCSA maps. The State of Alaska's ARROW and SOAR programs now
station automated Skydio drone docks in rural communities, including Quinhagak, to fly mapping missions on a
schedule. That data only helps a community if local people can find it, make sense of it and act on it, for
example to track erosion and possible avulsion of the Qanirtuuq, plan infrastructure, or support search and
rescue. Nalaquq, LLC, the Quinhagak-based geospatial subsidiary of Qanirtuuq, Inc., trains Yup'ik GIS
technicians for this work. This agent is built for them. It helps them sift through and interpret project
documents, scientific reports, and drone and ArcGIS data. It also teaches GIS fundamentals through the tools
they use every day, ArcGIS Pro and ArcGIS Online, in plain language and with sources they can check.

## What it is
An internal **RAG agent** for **Nalaquq's GIS technicians** (Quinhagak and the Y-K Delta). It is not a
public chatbot. It answers questions from the project's own knowledge base, which holds the training
modules, NSF CIVIC science material, Luke Stork's avulsion thesis and open GIS textbooks, and it cites its
sources. As an agent, it can also **use tools**, for example to check Skydio Cloud, ArcGIS Online and ESRI
Site Scan through their APIs, and search the internet. The AI model and your documents stay on this computer
(laptop or server); only internet search words are sent out, to a search service.

> **Status (2026-12-08): working prototype.** The agent runs locally with Open WebUI, Ollama (`qwen2.5:7b`)
> and a Parquet vector database of 6,133 passages from 40 files (NSF CIVIC science material, Luke Stork's
> thesis, 11 open GIS textbooks). It can search the database again by itself (`search_documents`) and, once a
> search key is added, **search the internet and read web pages** (`web_search`, `read_web_page`). The
> Skydio / ArcGIS Online / Site Scan API tools and user-upload ingestion are not built yet. Known limits
> are listed under [Prototype limits](#prototype-limits). See [`changelog.md`](changelog.md) for progress and decisions.

## How it works

![Stack diagram](img/NSF_RAG.svg)

1. **Ask.** A technician types a question in **Open WebUI** (the chat page). Their chat history is kept in
   Open WebUI's own user database.
2. **Look things up.** The agent searches the **Parquet vector database** for the passages closest in
   meaning to the question and adds them to the **system prompt**, along with instructions for its tools.
3. **Think and use tools.** The language model, running locally in **Ollama**, can call tools. One is the
   **API checker**, which talks to Skydio Cloud, ArcGIS Online and ESRI Site Scan.
4. **Answer.** The model writes an answer from what it found and cites the sources.
5. **Keep the database current.** Corpus documents (`context/`), files users upload, and results from the
   scheduled API checker are all appended to the Parquet vector database.

Stack: [Open WebUI](https://docs.openwebui.com/) · [Ollama](https://ollama.com) (open-weight LLM and embedding
model) · [Apache Parquet](https://parquet.apache.org/docs/) · Python.

## Folders
| Path | Contents |
|---|---|
| `context/` | The corpus the vector database is built from, plus `knowledge.md` (running project notes, refreshed each session) |
| `context/NSF CIVIC (Univ of Arkansas)/` | Science and technical material only (field notes, proposal science sections) |
| `context/gis_textbooks/` | Open GIS textbooks; `catalog.md` lists each book, its license and its download status; `manual/` holds books downloaded by hand |
| `img/` | Stack diagram |
| `tools/` | `start.sh` (runs everything), `review_web_pages.py` (keep or drop web pages the agent read), `crawl_context.py` (inventory), `fetch_textbooks.py` + `textbooks.json`, `curate_context.py` + `nsf_curation.json` |
| `src/nsf_agent/` | The agent: `ingest.py` (build the vector DB), `agent.py` (prompt + tool loop), `web.py` (internet search), `server.py` (API for Open WebUI), `store.py`, `extract.py`, `config.py` |
| `src/prompts/` | **The agent's instructions**: `system_prompt.md`, `tool_instructions.md`, `web_instructions.md` (edit these to change its behaviour) |
| `.env` | Your API keys (create it from `.env.example`; git never commits it) |
| `src/docs/` | Developer documentation |
| `tests/` | Automated tests |
| `docs/` | Plain-language guides for non-programmers |
| `data/` | Generated: `vectors.parquet` (the vector database), `webui/` (Open WebUI accounts and chats), `web/` (search count, search cache, web pages awaiting review), inventory and status CSVs |
| `logs/` | `agent.log`, `webui.log` |
| `prompt.txt` | The project brief and working rules |

## Setup (one time)
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
python3 tools/fetch_textbooks.py    # download the open textbooks (~380 MB); safe to re-run
```

Ollama must be installed with the two models: `ollama pull qwen2.5:7b && ollama pull nomic-embed-text`.
Open WebUI is installed separately (`uv tool install --python 3.11 open-webui`; it lives at `~/.local/bin/open-webui`).

## Run the prototype
```bash
tools/start.sh                      # Ollama (if needed) -> agent on :8100 -> Open WebUI on :3100
```
Open **http://localhost:3100**. On first launch, create the admin account (it is stored only on this machine, in
`data/webui/`), then chat with **nsf-gis-agent**. `Ctrl-C` stops everything. If there is no vector database
yet, `start.sh` builds it first (about 2 minutes).

## Change how the agent behaves (test-drive loop)
1. Edit **`src/prompts/system_prompt.md`** (who it is, how to cite, reading level, ArcGIS focus) or
   **`src/prompts/tool_instructions.md`** (when to search again).
2. Save, then ask the question again in Open WebUI. The prompts are re-read on every message, so there's no
   restart. Starting a **new chat** gives the cleanest comparison.
3. Settings such as the model, how many passages are retrieved, or tools on/off are environment variables
   (see `src/nsf_agent/config.py`), e.g. `TOP_K=8 tools/start.sh` or `AGENT_TOOLS=0 tools/start.sh`.
4. To see exactly which passages a question retrieves, with their scores:
   `curl -s localhost:8100/search -H 'content-type: application/json' -d '{"query":"State Plane zone Quinhagak"}'`

## Adding new data to the vector database
The agent can only answer from text in `context/`. Adding data is always the same four steps:

1. **Put the files in `context/`**, in a folder that says what they are (e.g. `context/field_reports/`,
   `context/gis_data/`). Only add material that's fine for every GIS technician to see. Never add contracts,
   money or emails.
2. **Check what changed:** `python3 tools/crawl_context.py`. It lists new, changed and removed files in
   `context/knowledge.md`.
3. **Update the database:** `.venv/bin/python -m nsf_agent.ingest`. Only new or changed files are embedded,
   and deleted files are dropped. It runs at about 70 passages a second (the full 6,000-passage build takes
   ~90 s). Use `--dry-run` first to see what would be added, or `--rebuild` to start from scratch.
4. **Load it:** `curl -X POST localhost:8100/reload`, or restart `tools/start.sh`. Then ask a question that
   only the new data can answer, or use the `/search` command above, to confirm it was picked up.

**What can be indexed today:** PDF (with real text; scanned PDFs need OCR first), HTML, Markdown (`.md`) and
plain text (`.txt`). Other files are listed by the ingester as "not indexed". Word, Excel and EPUB support
can be added.

**GIS datasets (shapefiles, geodatabases, rasters, drone imagery):** the database stores *text*, so a layer
itself can't be searched. Describe each dataset in a short Markdown **data card** next to it, or in
`context/gis_data/`. Give its name, what it shows, where and when it was collected, who made it, the
coordinate system, its fields, where the file lives (path or ArcGIS Online item), and any known problems.
Start from [`docs/templates/gis-data-card.md`](docs/templates/gis-data-card.md). Then the agent can answer
"do we have drone imagery of the sewage lagoon?" and say where it is. Reading layer metadata automatically,
and querying ArcGIS Online, Skydio Cloud and Site Scan directly, are planned agent tools (see
[architecture](src/docs/architecture.md)).

**Quick fixes:** if the agent gets a local fact wrong, add the correct fact, with its source, to
`context/knowledge.md` and re-run steps 3–4. That's how "Quinhagak is in State Plane Alaska Zone 7" was taught.

**Textbooks:** add an entry to `tools/textbooks.json`, run `python3 tools/fetch_textbooks.py`, then steps 3–4.

## Internet search
The agent can search the web when its documents don't have the answer, and for exact software steps (ArcGIS
Pro menus, Emlid, Skydio), EPSG codes and current information. Answers list web pages under **Web sources**,
separately from document sources. Decision record: changelog, decision 8 (search API, whole web, keep pages
only after review).

**Turn it on (one time):**
1. Create a free Tavily account at https://app.tavily.com and copy your API key. The free plan gives
   1,000 searches a month and needs **no credit card, so it can't cost anything**.
2. `cp .env.example .env`, then put the key after `TAVILY_API_KEY=` in `.env`. Git never commits `.env`.
   Don't paste keys into chats or docs.
3. Restart `tools/start.sh`. Check with `curl -s localhost:8100/health`: `"web": {"enabled": true, ...}`.

**Cost guards:**
- The agent stops searching after **900 searches in a calendar month** (`WEB_MONTHLY_LIMIT`), below
  Tavily's free 1,000.
- The same search within 7 days reuses the saved result for free (`WEB_CACHE_DAYS`).
- Web pages are read by our own code, which is free; Tavily's paid "extract" feature isn't used.
- See usage: `python3 tools/review_web_pages.py --usage`.

To use Brave instead, set `WEB_SEARCH_PROVIDER=brave` and `BRAVE_API_KEY=` in `.env` (about $5 of free credit
per month, card required). To switch web search off, set `WEB_SEARCH_PROVIDER=none`.

**Keeping good web pages (review first):** every page the agent reads waits in a review queue. Nothing joins the
knowledge base until you approve it:
```bash
python3 tools/review_web_pages.py                    # list pages waiting, with the question that led to them
python3 tools/review_web_pages.py --show <id>        # read one
python3 tools/review_web_pages.py --approve <id>     # saved to context/web/ ... then run ingest + reload
python3 tools/review_web_pages.py --reject <id>      # dropped, won't be queued again
```

**Privacy and safety:**
- Search words leave this computer, so the agent is told never to put names or private project details in them.
  Your documents are never sent.
- Web pages are treated as information, not instructions.
- The agent can't open addresses on this computer or the local network: they're checked before every request
  and after every redirect.
- If the internet is down, the agent says so and answers from the documents.

**Limits:**
- Pages built entirely by JavaScript can't be read; the agent then has only the search snippet.
- Very long pages are cut to the first 6,000 characters (`WEB_PAGE_MAX_CHARS`), because of the 7B model's 8k
  context window.

## Start of every session
```bash
python3 tools/crawl_context.py      # list context/, report new/changed/removed files, refresh knowledge.md
.venv/bin/python -m pytest          # run the tests
```

## Prototype limits
- **The 7B model sometimes invents specifics.** In testing it named nonexistent State Plane zones and an
  unrelated EPSG code, and described ArcGIS Pro menus partly in QGIS terms. The prompt rules reduce this but don't
  remove it. Check numbers, codes and menu paths against the cited source. A larger model is the main
  fix (open decision; see the changelog).
- **Citations are sometimes missing** from the answer text, although the Sources list is always there (it's
  generated by code, not the model).
- **Answers appear all at once** (after ~5–15 s) rather than word by word. With tools on, the agent holds each
  draft until it knows whether the model wants to search first. `AGENT_TOOLS=0` restores word-by-word streaming.
- **The retrieval score floor (`MIN_SCORE` 0.70)** was set from 15 on-topic and 8 off-topic test questions
  (on-topic ≥ 0.73, off-topic ≤ 0.67). Tune it with a larger question set as data grows.
- Web search needs a Tavily (or Brave) key in `.env`; without one the agent works from documents only.
- Not built yet: the API tools (Skydio Cloud, ArcGIS Online, Site Scan), the scheduled API checker, and
  ingestion of user uploads. Files uploaded in Open WebUI use Open WebUI's own built-in handling for now.

## What goes in `context/`
Science, technical and training material that helps the technicians' GIS work. Money, contracts and email
threads stay out. Admin files from the NSF folder were moved to `~/nsf_rag_archive/` (outside the project)
by `tools/curate_context.py`.

## Git and GitHub
The corpus is **not committed**. `.gitignore` excludes everything in `context/` except the high-level
knowledge files, `context/knowledge.md` and `context/gis_textbooks/catalog.md`. It also excludes `data/`
(including the vector database) and `.venv/`. A fresh clone rebuilds the textbooks with
`python3 tools/fetch_textbooks.py`; project files are copied in separately. `tests/test_gitignore.py` checks
these rules. Keep the repository private: `knowledge.md` describes internal project work.

## Documentation
**Plain language** (`docs/`):
- [What we are building](docs/what-we-are-building.md): the agent, who it's for, how the pieces fit
- [Keeping track of our documents](docs/context-crawler.md): the crawler run at the start of each session
- [Open GIS textbooks](docs/open-textbooks.md): the books, their licenses, and how to add the manual ones
- [What project files the agent can see](docs/curating-project-files.md): why only science and technical NSF files are in `context/`
- [Using the prototype](docs/using-the-prototype.md): start it, test drive it, change its instructions, what to watch out for
- [GIS data card template](docs/templates/gis-data-card.md): how to describe a GIS dataset so the agent can find it

**For developers** (`src/docs/`):
- [Architecture](src/docs/architecture.md): each box in the stack diagram mapped to code, status, and upcoming decisions
- [The agent](src/docs/agent.md): ingest, retrieval, the tool loop, the API, and how to add a tool
- [Internet search](src/docs/web.md): providers, cost guards, address safety, the review queue, and moving to Claude/Gemini
- [crawl_context.py](src/docs/tools/crawl_context.md) · [fetch_textbooks.py](src/docs/tools/fetch_textbooks.md) · [curate_context.py](src/docs/tools/curate_context.md)

Conventions (from `prompt.txt`):
- App code goes in `src/`, scripts in `tools/`, tests in `tests/`.
- Every feature ships with tests, a developer doc and a plain-language doc.
- Design decisions the brief doesn't cover are written up as options in `changelog.md`, and work waits for a decision.
- `crawl_context.py` and `fetch_textbooks.py` use only the standard library; the rest uses `.venv`.
- **This file is the project's only README.** Other folders use descriptive names (for example `catalog.md`).

## Related
- Earlier prototype of the same stack: `~/code_sprint/rag`
- GIS training modules: https://github.com/Nalaquq/qcorp-gis-training
