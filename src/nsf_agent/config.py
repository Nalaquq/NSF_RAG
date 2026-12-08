"""Settings. Every value can be overridden with an environment variable, e.g.

    TOP_K=8 CHAT_MODEL=llama3.1:8b tools/start.sh
"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# --- Data -------------------------------------------------------------------------------------
CONTEXT_DIR = Path(os.getenv("CONTEXT_DIR", PROJECT_ROOT / "context"))
PARQUET_PATH = Path(os.getenv("PARQUET_PATH", PROJECT_ROOT / "data" / "vectors.parquet"))
TEXTBOOK_MANIFEST = Path(os.getenv("TEXTBOOK_MANIFEST", PROJECT_ROOT / "tools" / "textbooks.json"))
# File types the ingester reads. Everything else in context/ is reported and skipped.
INGEST_SUFFIXES = (".pdf", ".html", ".htm", ".md", ".txt")

# --- Prompts (plain files, re-read on every request: edit and test without restarting) ----------
PROMPTS_DIR = Path(os.getenv("PROMPTS_DIR", PROJECT_ROOT / "src" / "prompts"))
SYSTEM_PROMPT_FILE = PROMPTS_DIR / "system_prompt.md"
TOOL_PROMPT_FILE = PROMPTS_DIR / "tool_instructions.md"

# --- Models (Ollama) ----------------------------------------------------------------------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen2.5:7b")       # prototype default: installed, supports tool calls
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
NUM_CTX = int(os.getenv("NUM_CTX", "8192"))               # LLM context window (tokens)
# Low temperature = fewer invented facts. Used unless the request (e.g. Open WebUI's settings) sets one.
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.2"))
# nomic-embed-text was trained with these task prefixes; they improve retrieval.
DOC_PREFIX = os.getenv("DOC_PREFIX", "search_document: ")
QUERY_PREFIX = os.getenv("QUERY_PREFIX", "search_query: ")

# --- Chunking (characters). PDF chunks never cross pages, so citations keep page numbers. -----
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1200"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "200"))

# --- Retrieval ----------------------------------------------------------------------------------
TOP_K = int(os.getenv("TOP_K", "6"))                      # excerpts put in the system prompt
MIN_SCORE = float(os.getenv("MIN_SCORE", "0.70"))         # cosine floor: on-topic >= 0.73, off-topic <= 0.67 (changelog 0.4.0)
MAX_CHUNKS_PER_DOC = int(os.getenv("MAX_CHUNKS_PER_DOC", "3"))

# --- Agent --------------------------------------------------------------------------------------
AGENT_TOOLS = os.getenv("AGENT_TOOLS", "1") == "1"        # let the LLM call tools (search_documents)
MAX_TOOL_ROUNDS = int(os.getenv("MAX_TOOL_ROUNDS", "2"))  # tool-call rounds before the LLM must answer
TOOL_TOP_K = int(os.getenv("TOOL_TOP_K", "4"))            # excerpts returned per tool search
SHOW_TOOL_ACTIVITY = os.getenv("SHOW_TOOL_ACTIVITY", "1") == "1"  # show "Searching for ..." lines in chat
APPEND_SOURCES = os.getenv("APPEND_SOURCES", "1") == "1"  # code-generated Sources list under each answer

# The model name Open WebUI shows in its model picker.
AGENT_MODEL_NAME = os.getenv("AGENT_MODEL_NAME", "nsf-gis-agent")
