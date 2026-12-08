# Internet search (`src/nsf_agent/web.py`)

Decision 8 (changelog): a search **API** (A1, Tavily by default), the **whole web** (B3), and pages kept **only
after review** (C2).

## Tools offered to the LLM
`agent.active_tools()` returns `search_documents`, plus `web_search` and `read_web_page` when `config.web_enabled()`
is true (`WEB_SEARCH_PROVIDER` is `tavily` or `brave` **and** its key is set). `src/prompts/web_instructions.md` is
added to the system prompt only in that case. If the model calls a web tool while web search is disabled, it gets
"no tool named …" and nothing is requested.

| Tool | What happens | Becomes |
|---|---|---|
| `web_search(query)` | `web.search`: cache → monthly budget → provider API → count + cache | `WEB_RESULTS` hits (`kind: "web"`, snippet text), numbered after the existing excerpts |
| `read_web_page(url)` | `web.read_page` (checks below) → `web.queue_page` | one hit with up to `WEB_PAGE_MAX_CHARS` of page text |

Web hits go into `turn.hits` like document hits, so `[n]` numbering continues. `sources_footer` lists them
separately under **Web sources** as markdown links. A `WebError` becomes the tool result "Web error: … answer
from the knowledge base" plus a `_Web unavailable: …_` note in the chat, and the loop continues.

## Cost controls
- **Provider calls:**
  - Tavily: `POST /search`, `search_depth: "basic"` (1 credit), no `include_answer` or raw content.
  - Brave: `GET /res/v1/web/search`.
- **Monthly cap:** `data/web/usage.json` = `{"month": "YYYY-MM", "searches": n}`. It resets when the UTC month
  changes. `WEB_MONTHLY_LIMIT` (900) is checked **before** the API call; failed calls are not counted.
- **Cache:** `data/web/cache.json`, keyed by `sha1(provider|lower(query))`. Entries are pruned after
  `WEB_CACHE_DAYS` (7). A cached search isn't counted.
- **Page reading** is done by our own `httpx` code, which is free. Tavily's paid `/extract` is not used.
- **Price check (2026-12-08):**
  - Tavily: 1,000 free credits a month, no card; $0.008 per credit pay-as-you-go.
  - Brave: $5 monthly credit (~1,000 searches), card required, $5 per 1,000.

## `read_page` safety
- Only `http`/`https`, no `user:pass@`, ports 80/443 only.
- `localhost`, `*.local`, `*.internal`, `*.lan` and `*.home.arpa` are refused.
- **Every** address the host resolves to must be global (`ipaddress.is_global`, not multicast or reserved; IPv4-mapped IPv6
  is unwrapped), so a host with one public and one private address is refused.
- Redirects are followed manually (≤ 5), and each hop is re-checked.
- `WEB_FETCH_MAX_BYTES` (8 MB) is enforced while streaming, with a `WEB_TIMEOUT` of 20 s.
- Content: HTML → `extract.html_to_text` (the same cleaner as the corpus), PDF → PyMuPDF, `text/*` → as is. Anything
  else is refused.
- Remaining gap: DNS is resolved separately from the connection, so a host that changes its DNS answer between
  the check and the request (DNS rebinding) could slip through. Pinning the checked IP in the request would close
  this; acceptable for a local prototype with no secrets on the private network.
- Prompt injection: page text is wrapped as a numbered excerpt, and `web_instructions.md` says pages are
  information, not instructions. The agent has no tools that change anything, so the worst case is a misleading answer.

## Review queue (C2)
`queue_page` writes `data/web/pending/<sha1(url)[:12]>.json` (url, title, question, time, text ≤ 200k chars) unless
that id is already in `approved/` or `rejected/`. `tools/review_web_pages.py` (stdlib) lists, shows, approves
(→ `context/web/<slug>-<id>.md` with a `Source:` line, then indexed by the normal ingest) and rejects. Ids must match
`^[0-9a-f]{12}$`, so no path tricks. Everything under `data/` and `context/` stays out of git.

## Moving to Claude or Gemini (planned)
The tool schemas are standard JSON Schema function definitions, so both APIs accept them with a small adapter.
The Ollama-specific parts are `ollama_payload` and the stream parsing in `agent.run`. A model-backend interface
(Ollama / Claude / Gemini) would wrap those. Both providers also offer built-in web search, an option for later:
- Claude web search tool: $10 per 1,000 searches plus tokens; `max_uses` caps searches per request.
- Gemini grounding with Google Search: 5,000 free a month (Gemini 3.x), then $14 per 1,000.

Keeping our own `web_search` keeps the monthly cap, the cache, the review queue and provider independence. Switching to
built-in search would trade those for convenience.

## Tests
`tests/test_web.py` (50 tests, offline, with fake search APIs, pages and DNS) covers:
- `.env` loading and enabling.
- 20 unsafe URL forms (schemes, credentials, ports, loopback, RFC 1918, link-local/metadata, CGNAT, `0.0.0.0`,
  IPv6 loopback and mapped addresses, `.local`, a private DNS answer, mixed public and private answers) and public URLs
  allowed.
- Tavily and Brave parsing; the cache, its expiry, the monthly cap before any API call, the monthly reset, and API
  errors not being counted.
- Page extraction and truncation, a redirect to a metadata IP, redirect loops, size, type, empty pages, 404s and PDFs.
- The review queue: approve, reject with no re-queue, bad ids, usage.
- The agent: tools offered only with a key, search → read → answer with Web sources, failure reporting, disabled
  tools not running, and `/health`.

Live check (2026-12-08, no key needed for reading): pro.arcgis.com, doc.arcgis.com, epsg.io and docs.emlid.com
pages were read correctly, and `http://localhost:8100` was refused.
