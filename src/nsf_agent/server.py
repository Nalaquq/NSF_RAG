"""OpenAI-compatible API that Open WebUI connects to (the "Chat interface" box in img/NSF_RAG.svg).

    .venv/bin/uvicorn nsf_agent.server:app --port 8100       (tools/start.sh does this for you)

Endpoints: /v1/models, /v1/chat/completions (streaming and not), /search (debug retrieval),
/reload (re-read the vector DB after ingesting), /health.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from . import agent
from . import config as C
from .store import Store, StoreMissing

API_KEY = os.getenv("AGENT_API_KEY", "")     # optional; Open WebUI sends whatever key it is given

store: Store | None = None                    # set at startup (tests inject their own)
store_error = ""
client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global store, store_error, client
    if store is None:
        try:
            store = Store()
            print(f"Loaded {len(store)} chunks from {store.path}")
        except StoreMissing as exc:          # start anyway, and say so in the chat
            store_error = str(exc)
            print(f"WARNING: {exc}")
    client = httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10))
    yield
    await client.aclose()


app = FastAPI(title="NSF CIVIC GIS agent", lifespan=lifespan)


def check_key(authorization: str | None) -> None:
    if API_KEY and authorization != f"Bearer {API_KEY}":
        raise HTTPException(401, "invalid API key")


def chunk_event(cid: str, created: int, content: str | None, finish: str | None = None) -> str:
    delta = {"content": content} if content is not None else {}
    return "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": created,
                                  "model": C.AGENT_MODEL_NAME,
                                  "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"


async def answer_pieces(body: dict):
    if store is None:
        yield f"The knowledge base isn't loaded: {store_error}"
        return
    try:
        turn = await agent.prepare(body, store, client)
    except httpx.HTTPError as exc:
        yield f"[Could not reach Ollama at {C.OLLAMA_URL} to search the knowledge base: {exc}]"
        return
    async for piece in agent.run(turn, body, store, client):
        yield piece


@app.get("/v1/models")
async def models(authorization: str | None = Header(None)):
    check_key(authorization)
    return {"object": "list", "data": [{"id": C.AGENT_MODEL_NAME, "object": "model", "created": 0, "owned_by": "nalaquq"}]}


@app.post("/v1/chat/completions")
async def chat(request: Request, authorization: str | None = Header(None)):
    check_key(authorization)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "request body must be JSON")
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise HTTPException(400, "'messages' must be a list")
    cid, created = f"chatcmpl-{uuid.uuid4().hex}", int(time.time())

    if not body.get("stream"):
        text = "".join([p async for p in answer_pieces(body)])
        return JSONResponse({"id": cid, "object": "chat.completion", "created": created, "model": C.AGENT_MODEL_NAME,
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                          "finish_reason": "stop"}]})

    async def gen():
        async for piece in answer_pieces(body):
            yield chunk_event(cid, created, piece)
        yield chunk_event(cid, created, None, "stop")
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/search")
async def search(request: Request, authorization: str | None = Header(None)):
    """Debug: {"query": "...", "k": 6} -> the passages retrieval would use, with scores."""
    check_key(authorization)
    if store is None:
        raise HTTPException(503, store_error)
    body = await request.json()
    hits = store.search(await agent.embed_query(client, str(body.get("query", ""))), int(body.get("k", C.TOP_K)),
                        min_score=float(body.get("min_score", C.MIN_SCORE)))
    return [{k: h[k] for k in ("score", "title", "source", "page", "text")} for h in hits]


@app.post("/reload")
async def reload(authorization: str | None = Header(None)):
    """Re-read the vector DB after running ingest, without restarting."""
    global store, store_error
    check_key(authorization)
    try:
        if store is None:
            store = Store()
        else:
            store.load()
        store_error = ""
    except StoreMissing as exc:
        raise HTTPException(503, str(exc))
    return {"chunks": len(store)}


@app.get("/health")
async def health():
    from . import web
    return {"ok": store is not None, "chunks": len(store) if store else 0, "chat_model": C.CHAT_MODEL,
            "embed_model": C.EMBED_MODEL, "tools": [t["function"]["name"] for t in agent.active_tools()] if C.AGENT_TOOLS else [],
            "web": {"provider": C.WEB_SEARCH_PROVIDER, "enabled": C.web_enabled(), **web.usage()},
            "error": store_error or None}
