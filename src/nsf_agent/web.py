"""Internet search and page reading for the agent (decision 8: search API, whole web, keep pages after review).

Cost control (the search API is the only paid part):
- WEB_MONTHLY_LIMIT: our own cap on searches per calendar month (default 900, below Tavily's free 1,000)
- a cache: the same search within WEB_CACHE_DAYS reuses the stored results and is not counted
- pages are read by this module directly (free), never through a paid "extract" API

Safety:
- only http(s) URLs on the default ports; every host is resolved and must be a public internet address,
  re-checked after every redirect, so the LLM can't be steered into this computer or the local network
- size, time and content-type limits; text is extracted, nothing downloaded is executed
- page text is untrusted: it goes to the LLM as information (see src/prompts/web_instructions.md)

Every page read is queued in data/web/pending/ for review (tools/review_web_pages.py). Only pages a person
approves are copied into context/web/ and indexed.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from . import config as C
from .extract import clean, decode_html, html_to_text

USER_AGENT = "NalaquqGISAssistant/0.5 (research agent; reads pages it cites)"
MAX_REDIRECTS = 5
ID_RE = re.compile(r"^[0-9a-f]{12}$")


class WebError(Exception):
    """A problem the agent should report to the model (and the user) instead of crashing."""


# --- small JSON state files -----------------------------------------------------------------------

def _path(name: str) -> Path:
    return C.WEB_STATE_DIR / name


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)
    os.replace(tmp, path)


# --- budget and cache ----------------------------------------------------------------------------

def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def usage() -> dict:
    """{"month": "YYYY-MM", "searches": n, "limit": WEB_MONTHLY_LIMIT} for the current month."""
    u = _load(_path("usage.json"), {})
    n = u.get("searches", 0) if u.get("month") == _month() else 0
    return {"month": _month(), "searches": int(n), "limit": C.WEB_MONTHLY_LIMIT}


def _count_search() -> None:
    u = usage()
    _save(_path("usage.json"), {"month": u["month"], "searches": u["searches"] + 1})


def _cache_key(query: str) -> str:
    return hashlib.sha1(f"{C.WEB_SEARCH_PROVIDER}|{query.lower()}".encode()).hexdigest()


def _cache_get(query: str):
    entry = _load(_path("cache.json"), {}).get(_cache_key(query))
    if entry and time.time() - entry.get("t", 0) < C.WEB_CACHE_DAYS * 86400:
        return entry["results"]
    return None


def _cache_put(query: str, results: list[dict]) -> None:
    cache = _load(_path("cache.json"), {})
    horizon = time.time() - C.WEB_CACHE_DAYS * 86400
    cache = {k: v for k, v in cache.items() if v.get("t", 0) >= horizon}
    cache[_cache_key(query)] = {"t": time.time(), "results": results}
    _save(_path("cache.json"), cache)


# --- search providers ----------------------------------------------------------------------------

def _strip_tags(s: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", s or "").split())


async def _tavily(client: httpx.AsyncClient, query: str, n: int) -> list[dict]:
    r = await client.post("https://api.tavily.com/search", timeout=C.WEB_TIMEOUT,
                          headers={"Authorization": f"Bearer {C.TAVILY_API_KEY}"},
                          json={"query": query, "max_results": n, "search_depth": "basic",   # basic = 1 credit
                                "include_answer": False, "include_raw_content": False})
    if r.status_code != 200:
        raise WebError(f"Tavily returned HTTP {r.status_code}")
    return [{"title": _strip_tags(x.get("title", "")), "url": x.get("url", ""), "snippet": _strip_tags(x.get("content", ""))[:600]}
            for x in r.json().get("results", []) if x.get("url")]


async def _brave(client: httpx.AsyncClient, query: str, n: int) -> list[dict]:
    r = await client.get("https://api.search.brave.com/res/v1/web/search", timeout=C.WEB_TIMEOUT,
                         params={"q": query, "count": n},
                         headers={"X-Subscription-Token": C.BRAVE_API_KEY, "Accept": "application/json"})
    if r.status_code != 200:
        raise WebError(f"Brave Search returned HTTP {r.status_code}")
    return [{"title": _strip_tags(x.get("title", "")), "url": x.get("url", ""), "snippet": _strip_tags(x.get("description", ""))[:600]}
            for x in (r.json().get("web") or {}).get("results", []) if x.get("url")]


PROVIDERS = {"tavily": _tavily, "brave": _brave}


async def search(client: httpx.AsyncClient, query: str) -> tuple[list[dict], bool]:
    """(results, came_from_cache). Raises WebError when not configured, over budget, or on API failure."""
    query = " ".join(str(query).split())[:300]
    if not query:
        raise WebError("web_search needs a 'query'")
    if not C.web_enabled():
        raise WebError("web search is not configured (no API key)")
    cached = _cache_get(query)
    if cached is not None:
        return cached, True
    u = usage()
    if u["searches"] >= u["limit"]:
        raise WebError(f"this month's web-search limit ({u['limit']}) has been reached")
    try:
        results = await PROVIDERS[C.WEB_SEARCH_PROVIDER](client, query, C.WEB_RESULTS)
    except httpx.HTTPError as exc:
        raise WebError(f"could not reach the search service ({exc.__class__.__name__})") from exc
    _count_search()
    _cache_put(query, results)
    return results, False


# --- reading pages -------------------------------------------------------------------------------

def _public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not (addr.is_multicast or addr.is_reserved)


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


async def check_url(url: str) -> None:
    """Raise WebError unless url is http(s), on a default port, with no credentials, and every address the
    host resolves to is a public internet address."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise WebError("only http:// and https:// web addresses can be read")
    if p.username or p.password:
        raise WebError("web addresses with a user name or password are not allowed")
    try:
        port = p.port
    except ValueError:
        raise WebError("invalid port in web address")
    if port not in (None, 80, 443):
        raise WebError("only standard web ports (80/443) are allowed")
    host = p.hostname
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
            raise WebError("local network addresses are not allowed")
        try:
            addresses = await _resolve(host, port or (443 if p.scheme == "https" else 80))
        except OSError:
            raise WebError(f"could not find the website {host}")
    if not addresses or not all(_public(a) for a in addresses):
        raise WebError("that address points to this computer or a private network; not allowed")


def _pdf_text(raw: bytes) -> tuple[str, str]:
    import pymupdf
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        title = (doc.metadata or {}).get("title") or ""
        text = "\n\n".join(clean(page.get_text("text")) for page in doc)
    return title, text


async def read_page(client: httpx.AsyncClient, url: str) -> dict:
    """{"url", "title", "text" (capped at WEB_PAGE_MAX_CHARS), "truncated", "full_text"}."""
    url = str(url).strip()
    for _ in range(MAX_REDIRECTS + 1):
        await check_url(url)
        try:
            async with client.stream("GET", url, timeout=C.WEB_TIMEOUT, follow_redirects=False,
                                     headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf,text/plain"}) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise WebError(f"the page returned HTTP {r.status_code}")
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > C.WEB_FETCH_MAX_BYTES:
                        raise WebError("the page is too large to read")
                raw = bytes(buf)
        except httpx.HTTPError as exc:
            raise WebError(f"could not load the page ({exc.__class__.__name__})") from exc
        break
    else:
        raise WebError("too many redirects")

    if ctype == "application/pdf" or raw[:5] == b"%PDF-":
        title, text = _pdf_text(raw)
    elif "html" in ctype or (not ctype and raw.lstrip()[:1] == b"<"):
        title, text = html_to_text(decode_html(raw))
    elif ctype.startswith("text/"):
        title, text = "", clean(decode_html(raw))
    else:
        raise WebError(f"can't read this kind of file ({ctype or 'unknown type'})")
    if not text.strip():
        raise WebError("the page has no readable text")
    title = title or urlparse(url).hostname or url
    return {"url": url, "title": title, "text": text[:C.WEB_PAGE_MAX_CHARS],
            "truncated": len(text) > C.WEB_PAGE_MAX_CHARS, "full_text": text}


# --- review queue (decision 8, C2: keep good pages only after a person approves them) --------------

def page_id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def queue_page(page: dict, question: str = "") -> str:
    """Store a page that was read, for later review. Pages already approved or rejected are not re-queued."""
    pid = page_id(page["url"])
    if any((C.WEB_STATE_DIR / d / f"{pid}.json").exists() for d in ("approved", "rejected")):
        return pid
    _save(C.WEB_STATE_DIR / "pending" / f"{pid}.json", {
        "id": pid, "url": page["url"], "title": page["title"], "question": question[:500],
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "text": page["full_text"][:200_000]})
    return pid
