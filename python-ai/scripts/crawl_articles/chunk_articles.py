"""Read all raw_*.json → split docs into chunks → write chunked.json.

Strategy: fixed-size character chunking with overlap.
- CHUNK_SIZE = 500 chars (~100-150 tokens, fits nomic-embed-text 8K context)
- OVERLAP = 50 chars (10%) — preserves context across chunk boundaries

Why character not sentence: simple, predictable, works for both EN and VN.
Why overlap: chunk N's tail + chunk N+1's head = continuous reading.
Search hit at boundary còn ngữ cảnh ở chunk lân cận.
"""
from __future__ import annotations

import json
import logging
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


INPUT_DIR = Path("/data/articles")
OUTPUT_PATH = Path("/data/articles/chunked.json")
CHUNK_SIZE = 500
OVERLAP = 50

logger = logging.getLogger(__name__)


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split text into chunks of `size` chars with `overlap` between consecutive chunks."""
    if len(text) <= size:
        return [text.strip()] if text.strip() else []
    step = size - overlap
    chunks: list[str] = []
    for start in range(0, len(text), step):
        chunk = text[start:start + size].strip()
        if chunk:
            chunks.append(chunk)
        if start + size >= len(text):
            break
    return chunks


def load_raw_files(input_dir: Path) -> list[dict]:
    """Load all raw_*.json from input_dir. Returns list of source payloads."""
    payloads: list[dict] = []
    for path in sorted(input_dir.glob("raw_*.json")):
        with path.open(encoding="utf-8") as f:
            payload = json.load(f)
        logger.info("[LOADED] source=%s docs=%d", payload["source"], len(payload["documents"]))
        payloads.append(payload)
    return payloads


def chunk_all(payloads: list[dict]) -> list[dict]:
    """Iterate all docs in all sources, chunk each, build chunked records."""
    chunks: list[dict] = []
    for payload in payloads:
        for doc in payload["documents"]:
            text_chunks = chunk_text(doc["content"], CHUNK_SIZE, OVERLAP)
            for idx, chunk_content in enumerate(text_chunks):
                chunks.append({
                    "chunk_id": f"{doc['doc_id']}_c{idx:03d}",
                    "parent_doc_id": doc["doc_id"],
                    "chunk_idx": idx,
                    "total_chunks": len(text_chunks),
                    "source_tag": doc["source_tag"],
                    "url": doc["url"],
                    "title": doc["title"],
                    "lang": doc["lang"],
                    "content": chunk_content,
                })
    return chunks


def save_chunks(chunks: list[dict], path: Path) -> None:
    """Write chunks JSON. NO indent (intermediate file, not for humans)."""
    payload = {
        "chunked_at": datetime.now(timezone.utc).isoformat(),
        "chunk_size": CHUNK_SIZE,
        "overlap": OVERLAP,
        "total_chunks": len(chunks),
        "chunks": chunks,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
        f.write("\n")
    logger.info("[END] save_chunks path=%s size=%d", path, path.stat().st_size)


def print_stats(chunks: list[dict]) -> None:
    """Stats per source for sanity check."""
    per_source = Counter(c["source_tag"] for c in chunks)
    per_lang = Counter(c["lang"] for c in chunks)
    print(f"\nTotal chunks: {len(chunks)}")
    print("\nPer source:")
    for src, count in per_source.most_common():
        print(f"  {src:25s} {count:>5d} chunks")
    print("\nPer language:")
    for lang, count in per_lang.most_common():
        print(f"  {lang:25s} {count:>5d} chunks")


def main() -> int:
    """Entry point. Returns exit code 0=ok, 1=fail."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        payloads = load_raw_files(INPUT_DIR)
        chunks = chunk_all(payloads)
        save_chunks(chunks, OUTPUT_PATH)
        print_stats(chunks)
        print(f"\nOutput: {OUTPUT_PATH}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
