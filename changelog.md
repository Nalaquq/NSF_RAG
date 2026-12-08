# Changelog

All notable changes, reasoning and design decisions for the NSF CIVIC GIS Assistant.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Decisions waiting on the
project lead are marked **DECISION NEEDED** and written for non-programmers (prompt.txt, rule 4).

## [0.5.0] - 2026-12-08: internet search

### Decision 8 (from the project lead, 2026-12-08): **A1 + B3 + C2**
- **A1, a search API**, with Tavily as the provider and Brave as a built-in alternative. The lead was worried about
  cost, so prices were checked (2026-12-08):

  | Service | Free | After that | Card |
  |---|---|---|---|
  | Tavily | 1,000 credits/month (basic search = 1) | $0.008/credit | **not needed** |
  | Brave Search | ~$5 credit/month (~1,000 searches) | $5 per 1,000 | required (free plan ended 2026) |
  | Claude web search tool | none | $10 per 1,000 + tokens | n/a |
  | Gemini grounding (Google Search) | 5,000/month (Gemini 3.x) | $14 per 1,000 | n/a |

  *Reasoning:* Tavily's free plan without a card cannot generate a bill. Our own monthly cap (900) and a 7-day cache
  are added on top, and pages are read by our code rather than Tavily's paid extract.
- **B3, the whole web.** There's no allow-list; the web instructions point the model to makers' help sites for
  software steps.
- **C2, keep pages only after review.** Every page read is queued, and `tools/review_web_pages.py` approves pages
  into `context/web/`, where the normal ingest picks them up.
- **Noted for later:** the lead plans to move from Ollama to the **Claude or Gemini API**. The web tools are written to be
  model-independent (standard function schemas). The Ollama-specific code is isolated in `ollama_payload` and the
  stream parsing, and `src/docs/web.md` describes the adapter needed and the providers' built-in search options.

### Added
- **`src/nsf_agent/web.py`:**
  - Tavily and Brave providers, with the monthly budget (`data/web/usage.json`) checked before any API call and a
    query cache (`data/web/cache.json`).
  - `read_page` for HTML, PDF and text, with address safety (below).
  - The review queue (`data/web/pending/`).
- **Agent tools `web_search` and `read_web_page`.** They are offered only when a key is configured, with web hits
  numbered alongside document hits. Answers get a separate **Web sources** list with links. Web failures (no
  internet, limit reached, blocked address) are reported in the chat, and the agent answers from the documents.
  `MAX_TOOL_ROUNDS` went from 2 to 3 (search → read → answer).
- **`src/prompts/web_instructions.md`:** when to search, prefer makers' help pages, search once, never put
  private details in searches, treat pages as information not instructions, and label web facts. It is included only
  when web search is on.
- **Keys from `.env`:** a small loader in `config.py` that never overrides real environment variables.
  `.env.example` is committed, and `.env` is git-ignored (test added).
- **`tools/review_web_pages.py`** (list / show / approve / reject / usage; stdlib only).
- `/health` reports the web provider, whether it's enabled, and this month's searches.
- **Docs:** readme "Internet search"; `docs/using-the-prototype.md`; `src/docs/web.md`; the architecture table.
- **Tests:** `tests/test_web.py` (50) plus an HTML regression test. The suite totals **173, all passing**, offline.

### Security
- **The page reader can't reach this computer or the local network.** The model chooses the URL, so a malicious
  page could otherwise steer it to `localhost:8100`, the router or `169.254.169.254`. Only public addresses on ports
  80/443 are allowed, every resolved address is checked, every redirect is re-checked, and no credentials are
  allowed in URLs. 20 unsafe URL forms are tested. A remaining DNS-rebinding gap is documented in `src/docs/web.md`.

### Found and fixed
- **Emlid's docs read as empty.** The live test showed that Docusaurus sites put `class="navigation-with-keyboard"`
  on `<body>`, and the class-based navigation filter hid the whole page. Class/id filtering no longer applies to
  `html`/`body`/`main`/`article`, and ARIA roles are matched exactly (regression test added). The corpus HTML
  extraction was checked unchanged (same character counts). Zero-width characters are now stripped.
- **Live page-reader check** (no key needed): pro.arcgis.com (Georeference tab steps), doc.arcgis.com, epsg.io
  (EPSG:26937) and docs.emlid.com were read correctly, and `http://localhost:8100/health` was refused.
- **Not yet tested live:** real searches through Tavily, which needs the lead's key in `.env`.

### Decision record
The options as presented before the decision:

**Recommendation:** add internet search as **agent tools**, like the existing `search_documents`, not
through Open WebUI's built-in web search. Open WebUI's version pastes web results into the question before it
reaches the agent, which would mix them into the document search and the citations. As tools, the agent searches
the web only when its documents don't answer, keeps web sources separate in the Sources list, and stays testable.
Two tools: `web_search` (find pages) and `read_web_page` (read one page, using the same HTML cleaner the textbooks
use). The first priority is to stop the model inventing ArcGIS Pro menu paths and EPSG codes by letting it look
them up on pro.arcgis.com and epsg.io.

**Question A: which search service?** Every option sends the search words (not our documents) to an outside
service, which is the first time anything leaves this computer.
- **A1, a search API with a free tier (recommended to start):** Brave Search API or Tavily. Sign up, get a key,
  done. Tavily is built for AI agents and returns cleaned page text; Brave has its own index and a larger free
  quota. Check current pricing at sign-up.
- **A2, a self-hosted search engine (SearXNG):** free, no account, no per-search limits. It still asks Google,
  Bing and others behind the scenes, and needs Docker or a manual install (Docker isn't set up on this machine yet).
- **A3, DuckDuckGo without a key:** quickest for a demo, but unofficial and often rate-limited. Not for daily use.

**Question B: where may it search?**
- **B1, trusted sites first (recommended):** an editable list of sites we trust (Esri ArcGIS Pro/Online docs,
  Emlid, Skydio, NOAA/NGS, USGS, epsg.io, Alaska DOT&PF, Alaska DGGS) is searched first, and the open web only if
  nothing is found there. Answers say which kind of source they used.
- **B2, trusted sites only:** safest and most accurate for teaching, but it can't answer outside those sites.
- **B3, the whole web:** most coverage, most noise. A small model is easily misled by poor pages.

**Question C: should good web pages be kept?**
- **C1, no (recommended for now):** web results are used for the answer only.
- **C2, yes, with approval:** a page worth keeping is saved to `context/web/` and indexed after review.

Safeguards in any option: web text is treated as untrusted information, never as instructions (the agent has
no tools that change anything); every page is cited with its URL; if the internet is down (e.g. a Starlink
outage) the agent says so and answers from the documents.

## [0.4.0] - 2026-12-08: working prototype

### Added
- **The agent (`src/nsf_agent/`)**, following the stack sketch and reusing the tested design of
  `~/code_sprint/rag`. `extract`/`ingest` build `data/vectors.parquet` from `context/` (PDF per page, HTML,
  Markdown, text; incremental by SHA-256). `store` does cosine search. `agent` does prompt assembly and a real
  **tool-calling loop**: Ollama may call `search_documents` for follow-up searches, up to 2 rounds, then must answer.
  `server` is the OpenAI-compatible API for Open WebUI. Details are in `src/docs/agent.md`.
- **Editable prompts:** `src/prompts/system_prompt.md` and `tool_instructions.md`, re-read on every message so
  the project lead can test-drive changes without restarting.
- **`tools/start.sh`:** starts Ollama if needed, builds the DB if it's missing, then starts the agent (:8100)
  and Open WebUI (:3100). It refuses to start if a port is busy. Port choice: 8080 is OpenTAKServer, 3000/8001 is
  the code_sprint prototype.
- **Readme:** "Run the prototype", "Change how the agent behaves", **"Adding new data to the vector database"**
  (requested), and "Prototype limits". Also `docs/using-the-prototype.md`, the GIS data card template
  `docs/templates/gis-data-card.md`, `src/docs/agent.md`, and live status in `src/docs/architecture.md`.
- **`knowledge.md`, "Local reference facts":** Quinhagak is in State Plane **Alaska Zone 7** (EPSG:26937), from NOAA
  NGS 5 Appendix A (Zone 7 central meridian 162° W; zones are 4° wide). This was also the first live test of the
  add-data workflow: 6 chunks re-embedded, 39 files reused, `/reload`, and the correct answer followed.
- **Tests:** 27 in `tests/test_agent.py`, with a fake Ollama and a 4-row Parquet file. The suite totals **116, all passing**.
- `.gitignore`: `/logs/`.

### Prototype defaults (chosen to get a working prototype; each is one setting to change, and open for decision)
- **Chat model `qwen2.5:7b`:** already installed, supports tool calls, and fits the 8 GB GPU. See *Decision needed 7*.
- **`MIN_SCORE` 0.70:** on the real DB, 15 on-topic questions had a top score of 0.731–0.846 and 8 off-topic ones
  0.570–0.667. The floor sits in that gap. It was tuned on those same questions, so re-check it with a larger set.
- **`TEMPERATURE` 0.2** (used unless Open WebUI sends one): lower sampling temperature, fewer invented details.
- **User uploads** stay with Open WebUI's built-in handling for now. The sketch's "User upload documents → append
  to DB" path is not built.
- **No API tools yet** (Skydio Cloud, ArcGIS Online, Site Scan), because there are no API credentials or access details. The tool
  registry (`agent.TOOLS` / `run_tool`) is where they go.

### Found while test-driving with the real model (and what was done)
- **Proposal hypotheses presented as results.** "Is the Kanektok about to avulse?" got "credible threat", from the
  2025 proposal, although the retrieved thesis abstract concludes that none of the warning signs are present. *Fixed in the
  prompt:* proposals are plans, the thesis reports results, and the newer result wins. On retest the answer was "not imminent",
  citing the thesis.
- **Invented specifics with citations attached:** "Alaska Zone 8", "Zone 8201", "Alaska has two zones" (it has
  10), and EPSG:26910 (a California UTM zone) for Quinhagak. *Mitigated:* a prompt rule to cite only what an excerpt
  says and label general knowledge, temperature 0.2, and the zone fact added to `knowledge.md`. **Not solved:** the 7B
  model still invents codes and ArcGIS menu names at times. This is listed in the readme's "Prototype limits".
- **The model drafted an answer, then called the tool, then answered again**, so the user saw two answers. *Fixed in
  code:* while tools are offered, each round's text is held until the round ends, and a draft followed by a tool
  call is dropped (new tests). Cost: answers appear all at once instead of word by word. `AGENT_TOOLS=0` streams.
- **Stray citation lines, out-of-range "[2]", and "you can search the knowledge base".** Prompt rules were added for
  citation placement and for using the tool instead of telling the user to search.
- **HTML clean-up:** GIS Commons uses `<div class="nav">`/`sidebar1` menus, so the HTML extractor now skips elements
  by class/id with a tag stack. Thesis metadata title "Masters Thesis Final" → "Stork Thesis".
- **Correction to my own earlier statement** (0.4.0 session): I said Quinhagak falls in Zone 6. NGS 5 shows Zone 7.

### DECISION NEEDED 7: Which AI model should the agent use?
The model is the part that reads the passages and writes the answer. Bigger models invent fewer details but
are slower, and this laptop's graphics card has 8 GB of memory.
- **Option A, keep `qwen2.5:7b` (current):** fast (2–15 s per answer) and good at using tools, but it sometimes
  invents codes and menu names.
- **Option B, try a stronger model of similar size** (for example `llama3.1:8b` or a newer 7–9B model): about a 5 GB
  download and a one-line change (`CHAT_MODEL=…`). Compare both on the same test questions.
- **Option C, a larger model (14B+):** noticeably fewer mistakes, but it doesn't fit in 8 GB, so answers would be several
  times slower on this laptop. Better suited to a server with a bigger GPU.

## [0.3.1] - 2026-12-08

### Added
- **readme.md "Why we need this"**: a one-paragraph rationale requested by the project lead. It covers the growing
  need for GIS expertise in Yup'ik villages, the volume of geospatial data now collected in the Y-K Delta (including
  the State's ARROW/SOAR automated Skydio drone docks), Nalaquq's role, and the agent's two jobs: helping
  technicians sift through and interpret data, and teaching GIS fundamentals through ArcGIS Pro and ArcGIS Online.
  The existing description now sits under "What it is". *Sources checked:* the ARROW final report lists
  Quinhagak among its deployment regions, and SOAR is the follow-on Skydio X10 dock program (35 docks in
  Alaska). The Quinhagak dock itself comes from the project lead's first-hand knowledge; no public source
  naming it was found.

## [0.3.0] - 2026-12-08

### Decisions (from the project lead, 2026-12-08)
- **Decision 4, Git:** when the project goes to GitHub, commit the high-level knowledge files and
  **git-ignore the corpus** the vector database is built from.
- **Decision 5, one README:** a single `readme.md` in the root; no README files elsewhere.
- **Decision 6, it's a RAG agent, not a chatbot**, as drawn in the stack sketch `img/NSF_RAG.svg`. The LLM
  (Ollama) calls tools. One is a scheduled API checker for Skydio Cloud, ArcGIS Online and ESRI Site Scan.
  Corpus documents, user uploads and API results are appended to the Parquet vector database, and user history
  lives in Open WebUI's user database.

### Added
- **`.gitignore`**: everything under `context/` is ignored except `context/knowledge.md` and
  `context/gis_textbooks/catalog.md`. `data/` (inventory, textbook status, the future Parquet DB),
  `*.parquet`, `.venv/`, Python caches, `.env*` and keys are ignored too. Git can't re-include a file whose
  parent folder is excluded, so the rules ignore `context/*`, re-include the `gis_textbooks/` folder,
  ignore its contents, then re-include `catalog.md`.
- **`tests/test_gitignore.py`** (27 tests): builds a throwaway git repository with the real `.gitignore` and
  checks 12 paths that must be committed, 14 that must be ignored (including a new, unknown folder in
  `context/`), and that `git add -A` stages only the two knowledge files from `context/`. *Found on its first
  run:* a comment at the end of the `/data/` line made git treat the whole line as the pattern, so `data/` was
  **not** ignored. Fixed by moving the comment to its own line.
- **`src/docs/architecture.md`**: every box in the stack sketch mapped to a planned module, with its status
  and the decisions still to come (how uploads reach the DB, scheduled vs live API data, where API
  credentials live and how often to poll, the chat model).

### Changed
- **One README.** `docs/README.md` and `src/docs/README.md` were deleted, and their indexes and developer
  conventions merged into the root `readme.md`. The textbook status file `context/gis_textbooks/README.md`
  was renamed **`catalog.md`** (`fetch_textbooks.CATALOG_NAME`), with its tests, docs and `knowledge.md`
  updated. The `README.md` files inside the downloaded web-mapping workbook are third-party book content and
  git-ignored.
- **Agent framing from the sketch:** the readme now shows the stack diagram and walks through it in 5 steps.
  `docs/what-we-are-building.md` explains why it's an agent rather than a chatbot and describes the tools and
  the scheduled API checker. `knowledge.md` records the architecture.
- The Decision 3 hosting note ("keep the repo private because it would publish `context/`") is superseded by
  the `.gitignore`. The repo should still be private, because `knowledge.md` describes internal work.

### Fixed
- **`fetch_textbooks.py` extracted macOS junk.** The web-mapping zip contained `__MACOSX/…/._readme.md`
  resource-fork files: binary data with a `.md` name, which would have broken ingestion. Members inside
  `__MACOSX/` or named `._*` are now skipped (new test). The book was re-fetched and the junk is gone.

### Tests
89 passing (crawler 18, curation 18, fetcher 26, gitignore 27).

## [0.2.0] - 2026-12-08

### Decisions (from the project lead, 2026-12-08)
- **Decision 1, textbook licenses: Option B, all textbooks**, including non-commercial (NC) licenses.
  Consequence: if the agent is ever used for paid work, review the NC books first (they are tagged in
  `tools/textbooks.json` and in `data/textbooks_status.csv`).
- **Decision 2, NSF CIVIC files: keep only the scientific and technical details** (Option A). Everything
  else leaves `context/`.
- **Decision 3, audience and framing:** this is a **RAG-based agent, not a chatbot**, available **only to
  Nalaquq's GIS technicians**. It will not be publicly accessible. Consequences:
  - Public-exposure risk is out of scope. The thesis (not yet approved) and the proposal science sections
    ("Not for distribution") can stay in `context/`.
  - Decision 2 still stands. Admin files stay out because they aren't relevant to the technicians' work,
    not because of public access.
  - All docs now say "agent" and name the audience. The "everything in `context/` is searchable by every
    user" warning now means every Nalaquq GIS technician, which is the intended audience.
  - Hosting note: if the project goes on GitHub, keep the repository private, because a public repo would
    publish `context/` regardless of who can use the agent.

### Added
- **`tools/curate_context.py` + `tools/nsf_curation.json`**: allow-list curation of a context folder.
  It runs as a dry run by default, and `--apply` executes the plan. Listed files stay; listed PDFs are trimmed to given page
  ranges; everything else is **moved** (never deleted) to an archive outside the project, with
  SHA-256 verification of each move and a CSV log of what moved and why. It is safe to re-run, and it refuses to
  overwrite the archive, to accept paths outside the folder, or to put the archive inside `context/`.
  - *Reasoning:* moving instead of deleting keeps the decision reversible (the NSF README also says
    the originals are still in OneDrive). The archive lives outside the project
    (`~/nsf_rag_archive/`) so it can never be ingested, served or committed by accident.
  - *Why page extraction:* each full NSF proposal (~120 pages) mixes the science with budgets, salaries,
    CVs, current-and-pending support and collaborator lists. Keeping or dropping the whole file would either
    leak personal and financial details or lose the project description. The first line of every page was
    read to pick the ranges.
- **Applied to NSF CIVIC (Univ of Arkansas):** 221 files → 5.
  - Kept: the three Phase 2 field and training notes.
  - New extracts: *Phase 1 proposal - science sections.pdf* (18 of 122 pages: summary, project description,
    references, facilities and equipment, data management plan) and *Phase 2 proposal - science sections.pdf*
    (26 of 120 pages: the same sections).
  - Moved out (218): 114 emails; agreements and amendments; invoices, templates and payment records; budgets
    and justifications; receipts; banking and PaymentWorks; compliance forms and financial statements; travel
    policy and NSF forms; the original full proposals; the standalone Phase 1 summary and description
    (duplicates of the extract); the panel reviews (confidential, evaluative); the Phase 1 discussion points
    and task list (community relations and project management); and the AIEW AI-literacy supplement request.
  - Checked: no email holds a technical attachment (the Phase 1 final report was only a SharePoint link).
    Listed in `knowledge.md` as worth adding if a copy turns up.
- **`tools/fetch_textbooks.py` + `tools/textbooks.json`**: a manifest of all 19 books (title, authors, year,
  license, source, method), and a downloader with content checks (a "PDF" must be a PDF), atomic installs,
  size limits, zip-slip/zip-bomb guards, an allow-list for archive members, polite sequential requests, and a
  status CSV plus a status block in `context/gis_textbooks/README.md`. Stdlib only.
  - **Downloaded 11 books (~380 MB):** Knudby *Remote Sensing*; TU Delft *Surveying and Mapping*; QGIS
    Training Manual 3.44; *GIS Commons*; UW *Web Mapping* workbook (markdown only); *Essentials of GIS*;
    *The Nature of Geographic Information*; *Mapping for a Sustainable World*; USGS Snyder *Map Projections*;
    NOAA NGS 5 *State Plane 1983*; *Geodesy for the Layman*. All were checked for readable text.
  - **7 need a manual download** (step-by-step in `docs/open-textbooks.md`): Maricopa, both WashU books
    (Pressbooks returns 403 to programs), the Earth Engine book (Springer/OAPEN 403), PDX (403), and the two
    Georgia books (web readers only, no download). *Reasoning:* these blocks are deliberate, so the tool
    doesn't try to get around them.
  - **1 unavailable:** Penn State GEOG 862 (GPS/GNSS) now returns 404. TU Delft and NOAA NGS 5 cover it.
  - *Corrections found while downloading:* TU Delft's license is **CC BY-NC-SA 4.0**, not "open/unknown". The
    LibreTexts *GIS Commons* "PDF" was only its 4-page table of contents, so the book now comes from the
    original giscommons.org (5 chapters, ~173,000 characters). The *Mapping for a Sustainable World* bit.ly link
    points to a dead host, so it now comes from the UN Digital Library (2021-06 edition), with the correct
    authors (Kraak, Roth, Ricker, Kagawa, Le Sourd).
- **Project environment:** `pyproject.toml` (PyMuPDF; pytest as a dev extra), `requirements.txt`, and `.venv/`.
- **`crawl_context.py`:** `--skip-links-under` (default `gis_textbooks`). The web-mapping workbook added
  about 260 library links (jQuery and so on) to `knowledge.md`, burying the 21 project links. `replace_block` now takes
  custom markers so the textbook fetcher can reuse it.
- **Tests:** 18 crawler + 18 curation + 25 fetcher = **61, all passing** (0.5 s, offline).
- **Docs:** lay pages `docs/curating-project-files.md` and a rewritten `docs/open-textbooks.md`;
  developer pages `src/docs/tools/curate_context.md` and `src/docs/tools/fetch_textbooks.md`; updated readme,
  crawler docs and `knowledge.md` synthesis.

### Security note
- After the move, the crawler's one-time "Removed (218)" list put the archived file names (e.g. banking
  emails) into `context/knowledge.md`. The crawler was run again so the list cleared, and the developer doc now
  records this step. `knowledge.md` was checked afterwards for admin terms; none remain.

### Next
- Build ingestion (`src/`): PDF, HTML and markdown/txt into one Parquet store, reusing the code_sprint design.
  Open questions for then: whether to include `~/qcorp-gis-training`, and the chat model.

## [0.1.0] - 2026-12-08

### Reviewed
- **Everything in this folder:** `prompt.txt`, `readme.md` and `changelog.md` (both empty), `context/knowledge.md`,
  `context/Stork_Thesis.pdf` (88 pp.), and the `NSF CIVIC (Univ of Arkansas)` folder (221 files: 114 Outlook
  emails, 65 PDFs, 20 spreadsheets, 15 Word files, 4 text files, 3 CSVs). Its `00 START HERE` README, the
  proposal summary and description, and the three Phase 2 project-work notes were read in full.
- **`~/code_sprint/rag`**, the earlier prototype of the same stack (v0.5.1): PDF → chunks → `nomic-embed-text`
  → one Parquet file; a FastAPI server exposing an OpenAI-compatible API to Open WebUI; `qwen2.5:7b` in
  Ollama; an eval set (32/32), 28 tests and 8 ADRs. Its lessons carry over: the score floor tuned to 0.70,
  page-preserving chunks, per-document caps, Open WebUI memory handling, the CUDA segfault workaround
  (`CUDA_VISIBLE_DEVICES=""` for Open WebUI on this WSL2 machine), and port 3000 because OpenTAKServer
  already uses 8080.
- **Machine:** Ollama is installed with `qwen2.5:7b` and `nomic-embed-text`; Open WebUI 0.13.4 is at
  `~/.local/bin/open-webui`; the GPU is an RTX A4000 Laptop (8 GB); system Python is 3.10 with pytest 9.

### Prompt review (`prompt.txt`)
Ambiguities, and how they were read for this session (to be confirmed):
- "Openweb UI" / "openui" are taken to mean **Open WebUI** (the code_sprint prototype uses it too).
- Rule 2 says "crawl each directory in *knowledge*". This was read as "crawl `context/`, and write into
  `knowledge.md`".
- Rules 3 and 5 say "tool"/"test" and "tests". Folders are named `tools/` and `tests/`.
- Rule 6: the lay docs are in `docs/` at the root and the developer docs in `src/docs/`.
- The brief doesn't cover: which "APIs" (Skydio Cloud? ArcGIS Online?), who may use the chatbot and how
  they log in, what the chatbot may see from sensitive files, textbook licensing, or which LLM to use.
  The first two will come up when the app is designed. The licensing and sensitive-files questions are
  below as decisions.
- Suggestion: put the folder under git (`git init`) so every change is reversible. It is not a repository yet.

### Added
- **`tools/crawl_context.py`** (rule 2): walks `context/` and records path, kind, size, date and SHA-256
  for each file. It identifies files with missing or fake extensions from their first bytes, pulls links
  out of text files, compares against the last run (new, changed, removed) and lists identical copies.
  It writes `data/context_inventory.csv` and refreshes **only** a marked block at the bottom of
  `context/knowledge.md`. Standard library only. A full run takes 0.3 s.
  - *Reasoning:* the SHA-256 fingerprint will also be the key for incremental ingestion later (as in
    code_sprint), so only new or changed files get re-embedded. Writes are atomic (temp file + rename), so an
    interrupted run can't corrupt `knowledge.md`. The tool never follows symlinks out of `context/` and
    never modifies source documents.
  - *First-run findings:* 223 files (187 MB). Two PDFs have no real extension (`per diem for NSF phase 1`,
    `2025-03-10 Subaward.pdf (returned by …)`). One budget workbook is stored twice. 21 links
    were found in the training notes.
- **`tests/test_crawl_context.py`**: 16 tests, all in temporary folders. They cover classification, skip
  rules, symlink escape, URL cleaning, duplicates, hand-written text being preserved, a lone marker being
  refused, change detection, dry run writing nothing, a missing folder and a corrupt inventory. **16/16 pass.**
- **`context/gis_textbooks/README.md`**: open GIS textbook search results (rule 1). There are 16 web-search
  candidates with licenses, ranked by fit to the actual training topics, plus 3 public-domain US government
  references (USGS projections manual, NOAA State Plane manual, *Geodesy for the Layman*; listed from
  prior knowledge, links to verify). It also lists rejected sources (UCGIS BoK: copyright UCGIS; OpenDroneMap
  text: all rights reserved) and gaps (no open textbook for drone photogrammetry or fluvial
  geomorphology/avulsion). **Nothing has been downloaded yet** (see Decision 1).
- **`context/knowledge.md`**: the hand-written list is kept unchanged. Added below it: a session synthesis
  (project summary; what the technicians do, from the training notes; the 8th-grade reading-level
  requirement for key terms; the thesis findings; local resources; a sensitive-material warning; open items)
  and the auto-generated inventory block.
- **Docs:** `docs/` (lay: overview, crawler, textbooks) and `src/docs/` (developer: conventions,
  planned architecture, crawler internals). `readme.md` now describes the whole app.

### DECISION 1 (resolved in 0.2.0: Option B): Which textbook licenses do we accept?
Free textbooks come with different rules. Nalaquq is a company, which matters for "non-commercial" (NC) licenses.
- **Option A, safest (recommended):** public domain, CC BY and CC BY-SA only. That covers about 12 books,
  including the intro GIS, remote sensing, cartography, QGIS and US-government datum and projection manuals.
  There are no restrictions on how the chatbot is later used.
- **Option B, everything open:** Option A plus the NC books (Penn State, Saylor *Essentials of GIS*, *Digital
  Cartography*; 19 in all). This adds more depth, but if the chatbot is ever part of paid work, those books are
  a gray area.
- **Option C, none for now:** only our own material (training modules, project files, thesis).

### DECISION 2 (resolved in 0.2.0: Option A): What may the chatbot see from the NSF CIVIC folder?
That folder includes emails, invoices, bank-change letters, vendor IDs and receipts. Anyone who can use
the chatbot could ask about them.
- **Option A, science and training only (recommended for a technician chatbot):** proposals, project
  descriptions, reviews, reports, training notes and the thesis. Leave out emails, invoices, banking,
  receipts and budget workbooks.
- **Option B, everything:** most complete, but financial and personal details become searchable by every user.
- **Option C, two collections:** a "training" collection for everyone and an "admin" collection only staff can
  pick in Open WebUI. Most flexible, and a bit more work.
