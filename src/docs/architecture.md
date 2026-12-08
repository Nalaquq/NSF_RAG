# Architecture (developer view)

Source of truth: the stack sketch [`img/NSF_RAG.svg`](../../img/NSF_RAG.svg). This page maps each box in it to
code that exists or is planned. The system is a **RAG agent**: an LLM that retrieves from a vector database
**and** calls tools. It is not a plain chat-over-documents pipeline.

## The three loops in the sketch

### 1. Answer loop (per user message)
```
Open WebUI ──user query──▶ System prompt ◀──▶ Ollama (LLM)
    ▲                         ▲     ▲               │
    │                         │     │               ▼ tool calls
Response to user     Tool-chain     "Accesses       Tools
                     instructions    the DB"          │
                                    (retrieval)       ▼
                                        ▲      Scheduled API checker ──▶ API calls
                                        │
                              Parquet vector DB
```
- **Chat interface (Open WebUI)** talks to our service through an OpenAI-compatible endpoint
  (`/v1/models`, `/v1/chat/completions`), as in `~/code_sprint/rag` (ADR-006 there).
- **System prompt** = base instructions + **tool-chain instructions** (which tools exist and when to use
  them) + retrieved passages ("Accesses the DB").
- **Ollama** runs the LLM with tool calling. The service loops: LLM → tool call → tool result → LLM, until
  the LLM produces a final answer. Sources are appended by code, not by the model.

### 2. User loop
- **Append user history to User DB / User Database:** Open WebUI's own store (accounts, chats, Memory).
  We use it as-is rather than building one (code_sprint ADR-007 used Open WebUI Memory the same way).

### 3. Data loop (building the vector DB)
- **Corpus documents** = `context/` (see `tools/crawl_context.py`, `tools/fetch_textbooks.py`,
  `tools/curate_context.py`).
- **User upload documents** = files uploaded through Open WebUI.
- **Skydio Cloud, ArcGIS Online and ESRI Site Scan** → **API calls** → **Scheduled API checker**, which
  polls on a schedule (and can be triggered by a tool call).
- All three feed **Append results to DB** → **Parquet vector DB** (`data/`, chunks + float32 embeddings,
  SHA-keyed incremental appends as in code_sprint).

## Component status
| Sketch box | Planned module (`src/…`) | Status |
|---|---|---|
| Chat interface (OpenWebUI) | `server.py` (OpenAI-compatible API) + `tools/start.sh` | **Working** (Open WebUI 0.13.4 on :3100, agent on :8100) |
| System prompt + tool-chain instructions | `src/prompts/*.md` + `agent.build_system_prompt` | **Working**; files are re-read on every request |
| OLLAMA / LLM calls tools | `agent.run` (tool loop) + `agent.TOOLS` | **Working** with `search_documents`; `qwen2.5:7b` is the prototype default, and the model choice is still open |
| Accesses the DB | `store.Store.search` | **Working** (top 6, floor 0.70, ≤3 per file) |
| Corpus documents | `ingest.py` + `extract.py`: PDF, HTML, MD, TXT | **Working** (40 files → 6,133 chunks); EPUB, Word and Excel not yet |
| Tools: internet (not in the sketch; added by decision 8) | `web.py` + `web_search` / `read_web_page` | **Working** once a Tavily/Brave key is in `.env`; pages go to a review queue |
| User upload documents | upload → append | Planned |
| Scheduled API checker + API calls | Skydio / AGOL / Site Scan clients + scheduler | Planned; needs API access details |
| Append results to DB | `ingest.py` (incremental by SHA-256) | **Working** for corpus files |
| Parquet vector DB | `data/vectors.parquet` | **Working** (20 MB) |
| User Database | Open WebUI's built-in DB | Exists in Open WebUI |

## Decisions to bring to the project lead (rule 4) when we reach them
- How user uploads reach the Parquet DB: Open WebUI has its own upload RAG, so we can route uploads to our service or keep the two separate.
- Which API data gets **ingested on a schedule** vs **fetched live by a tool** (for example the latest Skydio flights vs a historical flight log).
- Where API credentials live (environment file outside git, OS keyring, …) and how often to poll.
- The chat model (tool-calling quality vs 8 GB of GPU memory).

## Repository policy
`.gitignore` keeps the corpus out of git: everything under `context/` is ignored except `context/knowledge.md`
and `context/gis_textbooks/catalog.md`. `data/` (including the Parquet DB) and `.venv/` are ignored too.
`tests/test_gitignore.py` checks this in a throwaway repository.
