#!/usr/bin/env bash
# Start the prototype: Ollama (if not running) -> agent server -> Open WebUI. Ctrl-C stops what it started.
#   tools/start.sh                      # then open http://localhost:3100
#   CHAT_MODEL=llama3.1:8b tools/start.sh
set -euo pipefail
cd "$(dirname "$0")/.."                       # project root

OLLAMA_BIN="$(command -v ollama || echo "$HOME/.local/ollama/bin/ollama")"
WEBUI_BIN="${WEBUI_BIN:-$HOME/.local/bin/open-webui}"
export OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434}"
AGENT_PORT="${AGENT_PORT:-8100}"
WEBUI_PORT="${WEBUI_PORT:-3100}"              # 8080 = OpenTAKServer, 3000/8001 = the code_sprint prototype
PY=.venv/bin/python
mkdir -p logs data/webui

pids=()
cleanup() { [ ${#pids[@]} -gt 0 ] && kill "${pids[@]}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

for port in "$AGENT_PORT" "$WEBUI_PORT"; do
  if ss -ltn 2>/dev/null | grep -q ":$port "; then
    echo "Port $port is already in use (is the prototype already running?). Set AGENT_PORT / WEBUI_PORT." >&2
    exit 1
  fi
done

if ! curl -sf "$OLLAMA_URL/api/version" >/dev/null; then
  echo "Starting Ollama..."
  "$OLLAMA_BIN" serve >logs/ollama.log 2>&1 & pids+=($!)
  for _ in $(seq 30); do curl -sf "$OLLAMA_URL/api/version" >/dev/null && break; sleep 1; done
fi

if [ ! -f data/vectors.parquet ]; then
  echo "No vector database yet - building it from context/ (a few minutes)..."
  "$PY" -m nsf_agent.ingest
fi

echo "Starting the agent on :$AGENT_PORT (log: logs/agent.log)"
"$PY" -m uvicorn nsf_agent.server:app --host 127.0.0.1 --port "$AGENT_PORT" >logs/agent.log 2>&1 & pids+=($!)
for _ in $(seq 30); do curl -sf "http://127.0.0.1:$AGENT_PORT/health" >/dev/null && break; sleep 1; done

# Open WebUI reads these on FIRST launch only; afterwards change them in Admin Panel -> Settings.
export DATA_DIR="$PWD/data/webui"
SECRET_FILE="$DATA_DIR/.webui_secret_key"
[ -f "$SECRET_FILE" ] || head -c 24 /dev/urandom | base64 > "$SECRET_FILE"
export WEBUI_SECRET_KEY="$(cat "$SECRET_FILE")"
export WEBUI_NAME="Nalaquq GIS Assistant"
export OPENAI_API_BASE_URL="http://127.0.0.1:$AGENT_PORT/v1"
export OPENAI_API_KEY="${AGENT_API_KEY:-local}"
export ENABLE_OPENAI_API=true
export ENABLE_OLLAMA_API=false                # show only the agent in the model picker
export DEFAULT_MODELS="nsf-gis-agent"

echo "Starting Open WebUI on http://localhost:$WEBUI_PORT (first launch takes a few minutes; log: logs/webui.log)"
# GPU hidden from Open WebUI: its small built-in embedding model segfaults in a CUDA call on this WSL2
# machine (found in ~/code_sprint/rag, CHANGELOG 0.4.1). Ollama still uses the GPU.
CUDA_VISIBLE_DEVICES="" "$WEBUI_BIN" serve --port "$WEBUI_PORT" 2>&1 | tee logs/webui.log
