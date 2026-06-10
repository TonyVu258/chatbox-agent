#!/usr/bin/env bash
set -euo pipefail

# Verify Option A stack:
# - python-ai stores text in local sqlite (/data/text) and vectors in FAISS or Qdrant
# - Ollama is a separate container on network myagent
#
# Run from repo root on your machine (NOT in sandbox):
#   docker compose up -d python-ai qdrant
#   bash scripts/verify-stack.sh
#
# All curl calls include timeouts (per project rule).

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY_URL="${PY_AI_PUBLIC_URL:-http://localhost:8001}"

echo "== python-ai /health =="
curl --max-time 8 -sS "${PY_URL}/health"
echo

echo "== python-ai /debug/state =="
curl --max-time 8 -sS "${PY_URL}/debug/state"
echo

echo "== Ingest 1 doc (admin/ingest) =="
curl --max-time 120 -sS -X POST "${PY_URL}/admin/ingest" \
  -H "Content-Type: application/json" \
  -d '{"items":[{"content":"AAA verify doc: project code CHATBOX-001.","source":"verify"}]}'
echo

echo "== RAG search (rag/search) =="
curl --max-time 120 -sS -X POST "${PY_URL}/rag/search" \
  -H "Content-Type: application/json" \
  -d '{"query":"What is the project code?","topK":3}'
echo

echo
echo "Tips to inspect vector data:"
echo "- FAISS: on host under CHATBOX_DATA_DIR (default /mnt/data/chatbox)/faiss — see docker-compose.yml."
echo "- Qdrant: open dashboard at http://localhost:6333/dashboard"
echo
