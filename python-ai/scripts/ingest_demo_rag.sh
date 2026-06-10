#!/usr/bin/env bash
set -euo pipefail

# Generate N demo docs and POST to python-ai /admin/ingest.
# Generated JSON includes "dedupe": false so each run inserts new rows (no content-based reuse).
# Pass --dedupe to generate_demo_rag.py if you want server dedupe by exact content match.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY_URL="${PY_AI_PUBLIC_URL:-http://localhost:8001}"
N="${N_DOCS:-100}"
SECRET="${SECRET_CODE:-BLUE-MANGO-7788}"
SECRET_INDEX="${SECRET_INDEX:-42}"
OUT="data/demo_rag_items.json"

mkdir -p data

python3 scripts/generate_demo_rag.py --n "$N" --secret "$SECRET" --secret-index "$SECRET_INDEX" --out "$OUT"

echo "Ingesting into ${PY_URL}/admin/ingest (dedupe=false from generated JSON; use --dedupe on generate to change) ..."
curl --max-time 300 -sS -X POST "${PY_URL}/admin/ingest" \
  -H "Content-Type: application/json" \
  --data-binary @"${OUT}"
echo

echo "Check state:"
curl --max-time 8 -sS "${PY_URL}/debug/state"
echo

echo "RAG search for secret (should retrieve the doc containing SECRET_CODE):"
curl --max-time 120 -sS -X POST "${PY_URL}/rag/search" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"What is the SECRET_CODE?\",\"topK\":5}"
echo

