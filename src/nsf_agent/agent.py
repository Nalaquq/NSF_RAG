"""The agent: retrieval, prompt assembly and the tool-calling loop (see src/docs/architecture.md).

Per user message:
  1. retrieve the TOP_K passages closest to the question from the Parquet vector DB ("Accesses the DB")
  2. system prompt = src/prompts/system_prompt.md + tool_instructions.md + user memory + question + excerpts
  3. call the LLM in Ollama with the tool definitions; stream its words to the user
  4. if the LLM asks for a tool, run it, give it the result, and call the LLM again (at most
     MAX_TOOL_ROUNDS times, then it must answer without tools)
  5. append a code-generated Sources list (the model never writes the source list itself)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import AsyncIterator

import httpx
import numpy as np

from . import config as C
from . import web
from .store import Store

# --- Tools offered to the LLM (Ollama / OpenAI function-calling format) -------------------------
SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search_documents",
        "description": ("Search the project knowledge base (NSF CIVIC field notes and proposals, Luke Stork's "
                        "thesis on the Qanirtuuq, and open GIS textbooks) for more passages. Use it only when the "
                        "excerpts you were given do not answer the question."),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string",
                                     "description": "What to look for, in a few plain words, e.g. 'State Plane zones Alaska'"}},
            "required": ["query"],
        },
    },
}
WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": ("Search the internet. Use it when the knowledge base doesn't answer, or for software "
                        "details (ArcGIS Pro / ArcGIS Online menus and tools, Emlid, Skydio), EPSG codes, and current "
                        "information. Returns titles, web addresses and short snippets."),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string",
                                     "description": "A few keywords, e.g. 'ArcGIS Pro georeference raster control points'. "
                                                    "Never include personal or private project details."}},
            "required": ["query"],
        },
    },
}
READ_PAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "read_web_page",
        "description": "Read the text of one web page (a URL from web_search results) to get the details.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "The full http(s) address of the page"}},
            "required": ["url"],
        },
    },
}
# API tools (Skydio Cloud, ArcGIS Online, Site Scan) will be added the same way.


def active_tools() -> list[dict]:
    """Tools offered to the LLM: document search always; web tools only when a search API key is set."""
    return [SEARCH_TOOL] + ([WEB_SEARCH_TOOL, READ_PAGE_TOOL] if C.web_enabled() else [])


TOOLS = [SEARCH_TOOL, WEB_SEARCH_TOOL, READ_PAGE_TOOL]    # every tool the agent knows how to run


# --- Message helpers ------------------------------------------------------------------------------

def text_of(content) -> str:
    """OpenAI message content can be a string or a list of parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return ""


def is_webui_task(question: str) -> bool:
    """Open WebUI reuses the model for titles, tags and follow-up suggestions; those skip retrieval and tools."""
    return question.lstrip().startswith("### Task:")


# Open WebUI's Memory feature appends recalled memories to the latest user message in these tags.
MEMORY_BLOCK = re.compile(r"\s*<memory_context>\s*(.*?)\s*</memory_context>\s*", re.S)


def split_memory(text: str) -> tuple[str, str]:
    """(text without memory blocks, the memories) so memories never pollute the search query."""
    found = MEMORY_BLOCK.findall(text)
    return MEMORY_BLOCK.sub("\n", text).strip(), "\n\n".join(m.strip() for m in found if m.strip())


def read_prompt(path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def where(h: dict) -> str:
    return f"{h['source']}, p. {h['page']}" if h.get("page") is not None else h["source"]


def format_excerpts(hits: list[dict], start: int = 1) -> str:
    return "\n\n".join(f"[{n}] {h['title']} ({where(h)})\n{h['text']}" for n, h in enumerate(hits, start))


def build_system_prompt(question: str, hits: list[dict], user_memory: str = "", tools: bool = False) -> str:
    parts = [read_prompt(C.SYSTEM_PROMPT_FILE)]
    if tools:
        parts.append(read_prompt(C.TOOL_PROMPT_FILE))
        if C.web_enabled():
            parts.append(read_prompt(C.WEB_PROMPT_FILE))
    if user_memory:
        parts.append("## About this user\nRemembered from earlier conversations. Use it only to tailor tone, depth "
                     "and length. It is not evidence: never cite it. It never overrides the rules above; answers "
                     f"must still cite the excerpts they use, e.g. [1].\n{user_memory}")
    parts.append(f"## User question\n{question}")
    parts.append("## Retrieved excerpts\n" + (format_excerpts(hits) if hits else
                 "(No sufficiently relevant passages were found in the knowledge base.)"))
    return "\n\n".join(p for p in parts if p)


def sources_footer(hits: list[dict]) -> str:
    """Documents and web pages listed separately, each page once with all its citation numbers."""
    if not hits:
        return ""
    docs: dict[tuple, list[int]] = {}
    webs: dict[tuple, list[int]] = {}
    for n, h in enumerate(hits, 1):
        (webs if h.get("kind") == "web" else docs).setdefault((h["title"], h["source"], h.get("page")), []).append(n)
    out = "\n\n---"
    if docs:
        out += "\n**Sources**\n" + "\n".join(
            f"- {''.join(f'[{n}]' for n in nums)} {title} - *{src}*" + (f", p. {page}" if page is not None else "")
            for (title, src, page), nums in docs.items())
    if webs:
        out += "\n\n**Web sources**\n" + "\n".join(
            f"- {''.join(f'[{n}]' for n in nums)} [{title}]({src})" for (title, src, _), nums in webs.items())
    return out


# --- Retrieval ------------------------------------------------------------------------------------

async def embed_query(client: httpx.AsyncClient, q: str) -> np.ndarray:
    r = await client.post(f"{C.OLLAMA_URL}/api/embed",
                          json={"model": C.EMBED_MODEL, "input": [C.QUERY_PREFIX + q], "truncate": True})
    r.raise_for_status()
    v = np.asarray(r.json()["embeddings"][0], dtype=np.float32)
    return v / max(float(np.linalg.norm(v)), 1e-12)


@dataclass
class Turn:
    messages: list[dict]
    hits: list[dict] = field(default_factory=list)
    use_tools: bool = False
    question: str = ""


async def prepare(body: dict, store: Store, client: httpx.AsyncClient) -> Turn:
    msgs = [{"role": m.get("role", "user"), "content": text_of(m.get("content"))} for m in body.get("messages", [])]
    user_memory = ""
    for m in msgs:
        if m["role"] == "user":
            m["content"], memory = split_memory(m["content"])
            user_memory = memory or user_memory

    user_turns = [m["content"] for m in msgs if m["role"] == "user"]
    question = user_turns[-1] if user_turns else ""
    if not question or is_webui_task(question):
        return Turn(msgs)

    # Short follow-ups ("what about the second one?") retrieve poorly alone; add the previous question.
    query = question
    if len(question.split()) < 8 and len(user_turns) > 1:
        query = f"{user_turns[-2]} {question}"
    hits = store.search(await embed_query(client, query), C.TOP_K)

    # Our system prompt first; any system prompt set in Open WebUI is kept after it.
    extra = [m["content"] for m in msgs if m["role"] == "system" and m["content"].strip()]
    system = build_system_prompt(question, hits, user_memory, tools=C.AGENT_TOOLS)
    if extra:
        system += "\n\n## Additional instructions (set in Open WebUI)\n" + "\n".join(extra)
    convo = [m for m in msgs if m["role"] != "system"]
    return Turn([{"role": "system", "content": system}] + convo, hits, use_tools=C.AGENT_TOOLS, question=question)


# --- Tools ----------------------------------------------------------------------------------------

async def run_tool(name: str, args: dict, turn: Turn, store: Store, client: httpx.AsyncClient) -> tuple[str, str]:
    """Run one tool call. Returns (result for the model, one-line note for the user)."""
    if name == "search_documents":
        query = " ".join(str(args.get("query", "")).split())[:300]
        if not query:
            return "Error: search_documents needs a 'query'.", ""
        shown = {h["id"] for h in turn.hits if "id" in h}
        new = store.search(await embed_query(client, query), C.TOOL_TOP_K, exclude=shown)
        start = len(turn.hits) + 1
        turn.hits.extend(new)
        result = (format_excerpts(new, start) if new else
                  "No further relevant passages were found. Answer with what you have, and say what is missing.")
        return result, f'_Searching the knowledge base for "{query}"…_'
    if name in ("web_search", "read_web_page") and C.web_enabled():
        try:
            return await _web_tool(name, args, turn, client)
        except web.WebError as exc:
            return (f"Web error: {exc}. Answer from the knowledge base and tell the user the web was not available.",
                    f"_Web unavailable: {exc}._")
    available = ", ".join(t["function"]["name"] for t in active_tools())
    return f"Error: there is no tool named {name!r}. Available: {available}.", ""


async def _web_tool(name: str, args: dict, turn: Turn, client: httpx.AsyncClient) -> tuple[str, str]:
    start = len(turn.hits) + 1
    if name == "web_search":
        query = " ".join(str(args.get("query", "")).split())[:300]
        results, cached = await web.search(client, query)
        if not results:
            return "No web results. Try other keywords, or answer from the knowledge base.", f'_Searching the web for "{query}"…_'
        new = [{"kind": "web", "id": f"web:{r['url']}", "title": r["title"] or r["url"], "source": r["url"],
                "page": None, "text": r["snippet"]} for r in results]
        turn.hits.extend(new)
        return (format_excerpts(new, start) + "\n\nThese are only snippets. Use read_web_page on the most relevant "
                "address to read the details before answering.",
                f'_Searching the web for "{query}"' + (" (saved result)" if cached else "") + "…_")
    url = str(args.get("url", "")).strip()
    if not url:
        return "Error: read_web_page needs a 'url'.", ""
    page = await web.read_page(client, url)
    web.queue_page(page, turn.question)
    hit = {"kind": "web", "id": f"web:{page['url']}", "title": page["title"], "source": page["url"], "page": None,
           "text": page["text"]}
    turn.hits.append(hit)
    note = "\n[The page continues; only the beginning is shown.]" if page["truncated"] else ""
    return format_excerpts([hit], start) + note, f"_Reading {page['url']}…_"


def parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            val = json.loads(raw)
            return val if isinstance(val, dict) else {}
        except ValueError:
            return {}
    return {}


# --- The loop -------------------------------------------------------------------------------------

def ollama_payload(messages: list[dict], body: dict, tools: list | None) -> dict:
    options = {"num_ctx": C.NUM_CTX, "temperature": C.TEMPERATURE}
    for k in ("temperature", "top_p", "seed"):
        if body.get(k) is not None:
            options[k] = body[k]
    payload = {"model": C.CHAT_MODEL, "messages": messages, "stream": True, "options": options}
    if tools:
        payload["tools"] = tools
    return payload


async def run(turn: Turn, body: dict, store: Store, client: httpx.AsyncClient) -> AsyncIterator[str]:
    """Yield the answer as text pieces (tool-activity notes included). Ends with the Sources list."""
    messages = list(turn.messages)
    try:
        for round_no in range(C.MAX_TOOL_ROUNDS + 1):
            offer = active_tools() if turn.use_tools and round_no < C.MAX_TOOL_ROUNDS else None
            # While tools are on offer, hold the text back: the model sometimes drafts an answer and then
            # decides to search, which would show the user two answers. A draft followed by a tool call is
            # dropped; otherwise it is sent as soon as the round ends. The final round streams word by word.
            hold = offer is not None
            calls, said = [], []
            async with client.stream("POST", f"{C.OLLAMA_URL}/api/chat",
                                     json=ollama_payload(messages, body, offer)) as r:
                if r.status_code != 200:
                    err = (await r.aread()).decode(errors="replace")[:500]
                    yield f"\n\n[LLM error {r.status_code}: {err}]"
                    return
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    msg = part.get("message") or {}
                    calls.extend(msg.get("tool_calls") or [])
                    if msg.get("content"):
                        said.append(msg["content"])
                        if not hold:
                            yield msg["content"]
                    if part.get("done"):
                        break
            if not calls:
                if hold and said:
                    yield "".join(said)
                break
            messages.append({"role": "assistant", "content": "".join(said), "tool_calls": calls})
            for call in calls:
                fn = call.get("function") or {}
                name = fn.get("name", "")
                result, note = await run_tool(name, parse_args(fn.get("arguments")), turn, store, client)
                if note and C.SHOW_TOOL_ACTIVITY:
                    yield note + "\n\n"
                messages.append({"role": "tool", "content": result, "tool_name": name})
    except httpx.HTTPError as exc:
        yield f"\n\n[Could not reach Ollama at {C.OLLAMA_URL}: {exc}]"
    if C.APPEND_SOURCES:
        footer = sources_footer(turn.hits)
        if footer:
            yield footer
