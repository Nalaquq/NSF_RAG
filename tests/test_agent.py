"""Tests for the agent: extraction, chunking, retrieval, prompts, the tool loop and the API.

Ollama is replaced by a fake (httpx.MockTransport) and the vector DB by a 4-row Parquet file,
so nothing here needs a GPU, models or the real corpus.
"""
import json
import sys
from pathlib import Path

import httpx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nsf_agent import agent, extract, ingest, server  # noqa: E402
from nsf_agent import config as C  # noqa: E402
from nsf_agent.store import Store, StoreMissing  # noqa: E402

# 3-d "embeddings": two GPS chunks from one file, one GPS chunk from another file, one unrelated.
ROWS = [
    ("c1", "notes/gps.txt", "GPS notes", None, "Level the base station over the known point.", [1.0, 0.0, 0.0]),
    ("c2", "notes/gps.txt", "GPS notes", None, "Measure the antenna height with a tape.", [0.95, 0.31, 0.0]),
    ("c3", "books/survey.pdf", "Surveying", 12, "RTK uses a base and a rover.", [0.9, 0.0, 0.43]),
    ("c4", "books/fish.pdf", "Salmon", 3, "Salmon return to the river in summer.", [0.0, 0.0, 1.0]),
]
QVEC = np.array([1.0, 0.0, 0.0], dtype=np.float32)


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "vectors.parquet"
    emb = np.array([r[5] for r in ROWS], dtype=np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    pq.write_table(pa.table({
        "chunk_id": [r[0] for r in ROWS], "source": [r[1] for r in ROWS], "title": [r[2] for r in ROWS],
        "page": pa.array([r[3] for r in ROWS], pa.int32()), "text": [r[4] for r in ROWS],
        "embedding": pa.FixedSizeListArray.from_arrays(pa.array(emb.ravel()), 3),
    }), path)
    return Store(path)


@pytest.fixture
def prompts(tmp_path, monkeypatch):
    d = tmp_path / "prompts"
    d.mkdir()
    (d / "system_prompt.md").write_text("You are the test assistant.")
    (d / "tool_instructions.md").write_text("Tools: search_documents.")
    monkeypatch.setattr(C, "SYSTEM_PROMPT_FILE", d / "system_prompt.md")
    monkeypatch.setattr(C, "TOOL_PROMPT_FILE", d / "tool_instructions.md")
    return d


# --- extraction & chunking ------------------------------------------------------------------

def test_html_drops_navigation_sidebars_and_scripts(tmp_path):
    page = tmp_path / "p.html"
    page.write_text("""<html><head><title>T</title><script>var x=1;</script></head><body>
        <div class="nav"><a>Home</a><a>Ch. 1</a></div><div class="sidebar1"><p>Widget text</p></div>
        <nav>Menu</nav><h2>Datums</h2><p>A datum is a reference surface.<br>It anchors coordinates.</p>
        <footer>Copyright</footer></body></html>""")
    title, [(page_no, text)] = extract.extract_html(page)
    assert title == "Datums" and page_no is None
    assert "A datum is a reference surface." in text and "It anchors coordinates." in text
    for junk in ("Home", "Widget", "Menu", "Copyright", "var x"):
        assert junk not in text


def test_html_prefers_main_content_when_marked(tmp_path):
    page = tmp_path / "p.html"
    body = "Real content. " * 30
    page.write_text(f"<html><body><div>Site banner</div><main><p>{body}</p></main></body></html>")
    _, [(_, text)] = extract.extract_html(page)
    assert "Site banner" not in text and "Real content." in text


def test_markdown_generated_blocks_are_removed(tmp_path):
    md = tmp_path / "k.md"
    md.write_text("# Notes\n\nKeep this fact.\n\n<!-- BEGIN AUTO-INVENTORY (x) -->\nfile list\n<!-- END AUTO-INVENTORY -->\n"
                  "<!-- BEGIN TEXTBOOK STATUS (x) -->\nstatus\n<!-- END TEXTBOOK STATUS -->\nAnd this.")
    title, [(_, text)] = extract.extract_text(md)
    assert title == "Notes" and "Keep this fact." in text and "And this." in text
    assert "file list" not in text and "status" not in text


def test_generic_pdf_metadata_titles_are_ignored():
    for t in ("Masters Thesis Final", "Microsoft Word - x.docx", "Untitled", "draft v2"):
        assert extract._generic_title(t)
    assert not extract._generic_title("Remote Sensing")


def test_display_title_uses_textbook_manifest(tmp_path):
    books = {"gis_textbooks/geo": "Geodesy Book", "gis_textbooks/rs.pdf": "Remote Sensing"}
    assert extract.display_title("gis_textbooks/rs.pdf", "x", books) == "Remote Sensing"
    assert extract.display_title("gis_textbooks/geo/ch2.html", "Chapter II", books) == "Geodesy Book: Chapter II"
    assert extract.display_title("NSF/Stork_Thesis.pdf", "", books) == "Stork Thesis"


def test_chunk_overlaps_and_drops_fragments():
    text = " ".join(f"word{i}" for i in range(600))
    parts = ingest.chunk(text, 500, 100)
    assert len(parts) > 3 and all(len(p) <= 500 for p in parts)
    assert parts[0].split()[-1] in parts[1]                       # overlap carries words over
    assert ingest.chunk("p. 4", 500, 100) == []                   # short fragment dropped


def test_find_files_skips_junk_and_symlinks(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    (tmp_path / "b.docx").write_bytes(b"PK")
    (tmp_path / ".hidden.md").write_text("x")
    (tmp_path / "__MACOSX").mkdir()
    (tmp_path / "__MACOSX" / "c.md").write_text("x")
    (tmp_path / "link.md").symlink_to(tmp_path / "a.pdf")
    use, other = ingest.find_files(tmp_path)
    assert [p.name for p in use] == ["a.pdf"] and [p.name for p in other] == ["b.docx"]


def test_ingest_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    ctx = tmp_path / "context"
    ctx.mkdir()
    (ctx / "n.txt").write_text("Set the base station over a known point and record its height. " * 5)
    out = tmp_path / "v.parquet"
    monkeypatch.setattr(C, "CONTEXT_DIR", ctx)
    monkeypatch.setattr(C, "PARQUET_PATH", out)
    assert ingest.main(["--dry-run"]) == 0
    assert not out.exists() and "1 new chunks" in capsys.readouterr().out


# --- retrieval & prompts ---------------------------------------------------------------------

def test_search_ranks_caps_per_file_and_applies_floor(store, monkeypatch):
    monkeypatch.setattr(C, "MAX_CHUNKS_PER_DOC", 1)
    hits = store.search(QVEC, k=6, min_score=0.5)
    assert [h["id"] for h in hits] == ["c1", "c3"]               # c2 capped (same file), c4 below floor


def test_search_excludes_already_shown_chunks(store):
    assert [h["id"] for h in store.search(QVEC, k=2, exclude={"c1"}, min_score=0.5)] == ["c2", "c3"]


def test_missing_store_raises_helpful_error(tmp_path):
    with pytest.raises(StoreMissing, match="nsf_agent.ingest"):
        Store(tmp_path / "nope.parquet")


def test_system_prompt_is_read_from_files_on_every_call(store, prompts):
    hits = store.search(QVEC, k=2, min_score=0.5)
    p = agent.build_system_prompt("How do I level it?", hits, tools=True)
    assert p.startswith("You are the test assistant.") and "Tools: search_documents." in p
    assert "## User question\nHow do I level it?" in p and "[1] GPS notes (notes/gps.txt)" in p
    (prompts / "system_prompt.md").write_text("EDITED PROMPT")
    assert agent.build_system_prompt("q", []).startswith("EDITED PROMPT")      # no restart needed
    assert "No sufficiently relevant passages" in agent.build_system_prompt("q", [])
    assert "Tools:" not in agent.build_system_prompt("q", [], tools=False)


def test_sources_footer_groups_pages():
    hits = [{"title": "A", "source": "a.pdf", "page": 2}] * 2 + [{"title": "N", "source": "n.txt", "page": None}]
    f = agent.sources_footer(hits)
    assert "- [1][2] A - *a.pdf*, p. 2" in f and "- [3] N - *n.txt*" in f and "None" not in f


def test_memory_is_split_from_question():
    q, mem = agent.split_memory("What is RTK?\n<memory_context>Prefers short answers</memory_context>")
    assert q == "What is RTK?" and mem == "Prefers short answers"


# --- fake Ollama --------------------------------------------------------------------------------

class FakeOllama:
    """Embeds everything as QVEC. Chat replies follow `script`: a list of turns, each either
    {"tool": "search_documents", "query": "..."} or {"say": "text"}."""

    def __init__(self, script):
        self.script = list(script)
        self.chat_payloads = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == "/api/embed":
            return httpx.Response(200, json={"embeddings": [QVEC.tolist() for _ in body["input"]]})
        self.chat_payloads.append(body)
        step = self.script.pop(0) if self.script else {"say": "(script empty)"}
        if "tool" in step:
            lines = [{"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": step["tool"], "arguments": step.get("args", {"query": step.get("query", "")})}}]},
                "done": True}]
        else:
            words = step["say"].split(" ")
            lines = [{"message": {"role": "assistant", "content": w + " "}, "done": False} for w in words]
            lines.append({"message": {"role": "assistant", "content": ""}, "done": True})
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())


@pytest.fixture
def api(store, prompts, monkeypatch, request):
    monkeypatch.setattr(C, "MIN_SCORE", 0.5)
    monkeypatch.setattr(C, "AGENT_TOOLS", True)

    def make(script):
        fake = FakeOllama(script)
        monkeypatch.setattr(server, "store", store)
        tc = TestClient(server.app)
        tc.__enter__()                                     # run the app's startup (lifespan)
        request.addfinalizer(lambda: tc.__exit__(None, None, None))
        server.client = httpx.AsyncClient(transport=httpx.MockTransport(fake), base_url=C.OLLAMA_URL)
        return tc, fake
    return make


def ask(tc, question, stream=False, **extra):
    body = {"model": C.AGENT_MODEL_NAME, "stream": stream, "messages": [{"role": "user", "content": question}], **extra}
    r = tc.post("/v1/chat/completions", json=body)
    assert r.status_code == 200, r.text
    if not stream:
        return r.json()["choices"][0]["message"]["content"]
    text = ""
    for line in r.text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            text += json.loads(line[6:])["choices"][0]["delta"].get("content", "")
    return text


# --- the agent loop & API ---------------------------------------------------------------------

def test_answer_without_tools_has_citations_and_sources(api):
    tc, fake = api([{"say": "Level it first [1]."}])
    out = ask(tc, "How do I set up the base station?")
    assert out.startswith("Level it first [1].")
    assert "**Sources**" in out and "GPS notes - *notes/gps.txt*" in out
    sent = fake.chat_payloads[0]
    assert sent["messages"][0]["role"] == "system" and "You are the test assistant." in sent["messages"][0]["content"]
    assert sent["tools"][0]["function"]["name"] == "search_documents" and sent["stream"] is True


def test_tool_call_runs_search_and_continues_numbering(api, monkeypatch):
    monkeypatch.setattr(C, "TOP_K", 1)
    monkeypatch.setattr(C, "TOOL_TOP_K", 1)
    tc, fake = api([{"tool": "search_documents", "query": "antenna height"}, {"say": "Measure it [2]."}])
    out = ask(tc, "How do I set up the base station?", stream=True)
    assert '_Searching the knowledge base for "antenna height"…_' in out
    assert "Measure it [2]." in out
    second = fake.chat_payloads[1]["messages"]
    assert second[-2]["role"] == "assistant" and second[-2]["tool_calls"]
    assert second[-1]["role"] == "tool" and second[-1]["content"].startswith("[2] ")    # numbering continues
    assert "[1]" in out.split("**Sources**")[1] and "[2]" in out.split("**Sources**")[1]


def test_tool_rounds_are_capped_then_answer_is_forced(api, monkeypatch):
    monkeypatch.setattr(C, "MAX_TOOL_ROUNDS", 2)
    tc, fake = api([{"tool": "search_documents", "query": "a"}, {"tool": "search_documents", "query": "b"},
                    {"say": "Done."}])
    out = ask(tc, "Long question about GPS?")
    assert "Done." in out and len(fake.chat_payloads) == 3
    assert "tools" in fake.chat_payloads[1] and "tools" not in fake.chat_payloads[2]   # last round: no tools


def test_unknown_tool_and_bad_arguments_do_not_crash(api):
    tc, fake = api([{"tool": "delete_everything", "args": {}}, {"tool": "search_documents", "args": "not json"},
                    {"say": "OK."}])
    out = ask(tc, "Question?")
    assert "OK." in out
    tool_msgs = [m for p in fake.chat_payloads for m in p["messages"] if m["role"] == "tool"]
    assert "no tool named 'delete_everything'" in tool_msgs[0]["content"]
    assert "needs a 'query'" in tool_msgs[-1]["content"]


def test_tools_can_be_switched_off(api, monkeypatch):
    monkeypatch.setattr(C, "AGENT_TOOLS", False)
    tc, fake = api([{"say": "Plain."}])
    ask(tc, "Question?")
    assert "tools" not in fake.chat_payloads[0]
    assert "Tools: search_documents." not in fake.chat_payloads[0]["messages"][0]["content"]


def test_open_webui_tasks_skip_retrieval_and_tools(api):
    tc, fake = api([{"say": "GPS Setup"}])
    out = ask(tc, "### Task:\nGenerate a title")
    assert out.strip() == "GPS Setup" and "Sources" not in out
    assert "tools" not in fake.chat_payloads[0] and fake.chat_payloads[0]["messages"][0]["role"] == "user"


def test_open_webui_system_prompt_is_kept_after_ours(api):
    tc, fake = api([{"say": "x"}])
    tc.post("/v1/chat/completions", json={"messages": [{"role": "system", "content": "Answer in Yup'ik too."},
                                                        {"role": "user", "content": "What is a datum?"}]})
    system = fake.chat_payloads[0]["messages"][0]["content"]
    assert system.index("You are the test assistant.") < system.index("Answer in Yup'ik too.")


def test_ollama_error_is_reported_in_chat(api, monkeypatch):
    tc, _ = api([])
    server.client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda req: httpx.Response(200, json={"embeddings": [QVEC.tolist()]}) if req.url.path == "/api/embed"
        else httpx.Response(500, text="model not found")), base_url=C.OLLAMA_URL)
    assert "[LLM error 500: model not found]" in ask(tc, "What is RTK?")


def test_models_health_and_bad_requests(api):
    tc, _ = api([])
    assert tc.get("/v1/models").json()["data"][0]["id"] == C.AGENT_MODEL_NAME
    assert tc.get("/health").json()["chunks"] == 4
    assert tc.post("/v1/chat/completions", json={"messages": "nope"}).status_code == 400
    assert tc.post("/v1/chat/completions", content=b"{not json").status_code == 400


def test_api_key_is_enforced_when_set(api, monkeypatch):
    tc, _ = api([])
    monkeypatch.setattr(server, "API_KEY", "secret")
    assert tc.get("/v1/models").status_code == 401
    assert tc.get("/v1/models", headers={"Authorization": "Bearer secret"}).status_code == 200


def test_missing_database_answers_with_instructions(prompts, monkeypatch):
    monkeypatch.setattr(server, "store", None)
    monkeypatch.setattr(server, "store_error", "data/vectors.parquet not found. Build it first: ...")
    monkeypatch.setattr(C, "PARQUET_PATH", Path("/nonexistent/v.parquet"))
    with TestClient(server.app) as tc:
        assert "isn't loaded" in ask(tc, "Hello?")
        assert tc.get("/health").json()["ok"] is False


def test_draft_written_before_a_tool_call_is_not_shown(api):
    tc, fake = api([{"say": "DRAFT answer that will be replaced"}, {"say": "Final [1]."}])
    # make the first reply a draft *plus* a tool call
    orig = fake.__call__

    def draft_then_tool(request):
        body = json.loads(request.content)
        if request.url.path == "/api/chat" and not fake.chat_payloads:
            fake.chat_payloads.append(body)
            fake.script.pop(0)
            lines = [{"message": {"content": "DRAFT answer "}, "done": False},
                     {"message": {"content": "", "tool_calls": [{"function": {"name": "search_documents",
                                                                              "arguments": {"query": "x"}}}]}, "done": True}]
            return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())
        return orig(request)

    server.client = httpx.AsyncClient(transport=httpx.MockTransport(draft_then_tool), base_url=C.OLLAMA_URL)
    out = ask(tc, "Question about GPS?", stream=True)
    assert "DRAFT" not in out and "Final [1]." in out and "Searching the knowledge base" in out


def test_answer_without_tool_call_is_sent_in_full_when_held(api):
    tc, _ = api([{"say": "One two three."}])
    assert ask(tc, "Question?", stream=True).startswith("One two three.")


def test_html_class_hints_never_hide_the_page_body(tmp_path):
    """Regression: Docusaurus puts class="navigation-with-keyboard" on <body> (docs.emlid.com)."""
    page = tmp_path / "d.html"
    page.write_text('<html><body class="navigation-with-keyboard"><nav class="navbar">Menu</nav>'
                    '<div role="navigation">Side links</div><main><article><h1>Base setup</h1>'
                    '<p>Place the base station over a known point.</p></article></main></body></html>')
    title, [(_, text)] = extract.extract_html(page)
    assert title == "Base setup" and "Place the base station over a known point." in text
    assert "Menu" not in text and "Side links" not in text
