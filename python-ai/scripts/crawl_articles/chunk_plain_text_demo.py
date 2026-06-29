"""Compare all chunking strategies on one plain-text document (Weaviate llms.txt).

Run:
    docker compose run --rm python-ai python /app/scripts/crawl_articles/chunk_plain_text_demo.py

Env:
    PLAIN_TEXT_INPUT — raw JSON path (default: raw_weaviate.json)
    RUN_SEMANTIC     — 1 = Ollama embeddings for semantic chunking
    RUN_AGENTIC      — 1 = Ollama chat for agentic chunking (slowest)
    OLLAMA_BASE_URL  — default http://ollama:11434
"""
from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Callable

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chunk_agentic import chunk_agentic
from chunk_strategies import (
    CHUNK_SIZE,
    DOCUMENT_MAX,
    OVERLAP,
    chunk_document,
    chunk_fixed_overlap,
    chunk_paragraph_pack,
    chunk_recursive,
    chunk_semantic,
    chunk_structural_markdown,
)

INPUT_PATH = Path(os.getenv("PLAIN_TEXT_INPUT", "/data/articles/raw_weaviate.json"))
OUTPUT_PATH = Path(
    os.getenv("CHUNK_COMPARE_OUTPUT", "/data/articles/chunk_compare_plain.json")
)
OLLAMA_BASE = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/")
RUN_SEMANTIC = os.getenv("RUN_SEMANTIC", "0").strip() == "1"
RUN_AGENTIC = os.getenv("RUN_AGENTIC", "0").strip() == "1"

logger = logging.getLogger(__name__)


@dataclass
class StrategyCtx:
    embed: Callable[[str], list[float]] | None
    chat: Callable[[str], str] | None


STRATEGIES: tuple[tuple[str, Callable], ...] = (
    ("fixed_overlap", lambda t, c: chunk_fixed_overlap(t)),
    ("document", lambda t, c: chunk_document(t)),
    ("structural_markdown", lambda t, c: chunk_structural_markdown(t)),
    ("paragraph_pack", lambda t, c: chunk_paragraph_pack(t)),
    ("recursive", lambda t, c: chunk_recursive(t)),
    ("semantic", lambda t, c: chunk_semantic(t, embed_fn=c.embed)),
    ("agentic", lambda t, c: chunk_agentic(t, chat_fn=c.chat)),
)


def load_plain_doc(path: Path) -> dict:
    logger.info("[START] load_plain_doc path=%s", path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    docs = payload.get("documents") or []
    if not docs:
        raise ValueError(f"no documents in {path}")
    doc = docs[0]
    logger.info("[END] load_plain_doc doc_id=%s chars=%d", doc["doc_id"], len(doc["content"]))
    return doc


def make_embed_fn() -> Callable[[str], list[float]]:
    model = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")

    def _embed(text: str) -> list[float]:
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(
                f"{OLLAMA_BASE}/api/embeddings",
                json={"model": model, "prompt": text},
            )
            resp.raise_for_status()
            vec = resp.json().get("embedding")
            if not isinstance(vec, list):
                raise ValueError("invalid embedding response")
            return vec

    return _embed


def make_chat_fn() -> Callable[[str], str]:
    model = os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")

    def _chat(prompt: str) -> str:
        with httpx.Client(timeout=180.0) as client:
            resp = client.post(
                f"{OLLAMA_BASE}/api/chat",
                json={
                    "model": model,
                    "stream": False,
                    "messages": [{"role": "user", "content": prompt}],
                    "options": {"temperature": 0},
                },
            )
            resp.raise_for_status()
            message = resp.json().get("message")
            if not isinstance(message, dict):
                raise ValueError("invalid chat response")
            content = message.get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty chat content")
            return content

    return _chat


def summarize(name: str, chunks: list[str]) -> dict:
    sizes = [len(c) for c in chunks]
    return {
        "strategy": name,
        "chunk_count": len(chunks),
        "min_chars": min(sizes) if sizes else 0,
        "max_chars": max(sizes) if sizes else 0,
        "avg_chars": round(mean(sizes), 1) if sizes else 0,
        "preview_first": chunks[0][:220] + ("..." if chunks and len(chunks[0]) > 220 else ""),
        "preview_mid": chunks[len(chunks) // 2][:220] + ("..." if chunks else ""),
    }


def _run_strategy(name: str, fn: Callable, text: str, ctx: StrategyCtx) -> tuple[list[str], str]:
    if name == "semantic" and not RUN_SEMANTIC:
        return chunk_paragraph_pack(text), "skipped Ollama embed — fell back to paragraph_pack (RUN_SEMANTIC=1)"
    if name == "agentic" and not RUN_AGENTIC:
        return chunk_structural_markdown(text), "skipped Ollama chat — fell back to structural_markdown (RUN_AGENTIC=1)"
    return fn(text, ctx), ""


def run_compare(doc: dict) -> dict:
    text = doc["content"]
    ctx = StrategyCtx(
        embed=make_embed_fn() if RUN_SEMANTIC else None,
        chat=make_chat_fn() if RUN_AGENTIC else None,
    )
    results: list[dict] = []
    all_chunks: dict[str, list[str]] = {}

    for name, fn in STRATEGIES:
        chunks, note = _run_strategy(name, fn, text, ctx)
        all_chunks[name] = chunks
        row = summarize(name, chunks)
        if note:
            row["note"] = note
        results.append(row)
        logger.info("[END] strategy=%s chunks=%d", name, len(chunks))

    return {
        "compared_at": datetime.now(timezone.utc).isoformat(),
        "source_file": str(INPUT_PATH),
        "doc_id": doc["doc_id"],
        "title": doc.get("title", ""),
        "source_tag": doc.get("source_tag", ""),
        "text_chars": len(text),
        "chunk_size_target": CHUNK_SIZE,
        "overlap": OVERLAP,
        "document_max": DOCUMENT_MAX,
        "run_semantic": RUN_SEMANTIC,
        "run_agentic": RUN_AGENTIC,
        "summary": results,
        "chunks_by_strategy": {
            name: [{"idx": i, "chars": len(c), "content": c} for i, c in enumerate(chunks)]
            for name, chunks in all_chunks.items()
        },
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if not INPUT_PATH.exists():
            logger.error("[ERROR] input not found: %s", INPUT_PATH)
            return 1
        doc = load_plain_doc(INPUT_PATH)
        payload = run_compare(doc)
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print("\nPlain-text chunking comparison")
        print(f"  Input : {INPUT_PATH} ({payload['text_chars']} chars)")
        print(f"  Output: {OUTPUT_PATH}\n")
        print(f"  {'Strategy':22s} {'Chunks':>6s} {'Min':>5s} {'Max':>5s} {'Avg':>6s}")
        print("  " + "-" * 50)
        for row in payload["summary"]:
            print(
                f"  {row['strategy']:22s} {row['chunk_count']:6d} "
                f"{row['min_chars']:5d} {row['max_chars']:5d} {row['avg_chars']:6.1f}"
            )
            if row.get("note"):
                print(f"    note: {row['note']}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
