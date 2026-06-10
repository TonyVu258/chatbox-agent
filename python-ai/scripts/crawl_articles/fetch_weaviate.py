"""Fetch Weaviate llms.txt — single-source RAG corpus fetcher.

Why llms.txt: Weaviate publishes AI-ready knowledge in 1 file (~940 lines markdown).
Zero parsing, zero pagination — just download + wrap into shared schema.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx


LLMS_URL = "https://weaviate.io/llms.txt"
OUTPUT_PATH = Path("/data/articles/raw_weaviate.json")
TIMEOUT_S = 30
SOURCE_TAG = "weaviate_llms"

logger = logging.getLogger(__name__)


def fetch_llms_txt() -> str:
    """Download llms.txt content. Returns markdown text.

    Raises httpx.HTTPError on network/HTTP failures.
    """
    logger.info("[START] fetch_llms_txt url=%s", LLMS_URL)
    try:
        response = httpx.get(LLMS_URL, timeout=TIMEOUT_S)
        response.raise_for_status()
        content = response.text
        logger.info("[END] fetch_llms_txt chars=%d", len(content))
        return content
    except httpx.HTTPError as exc:
        logger.error("[ERROR] fetch_llms_txt %s", exc)
        raise


def build_payload(content: str) -> dict:
    """Wrap raw content vào shared schema (1 document)."""
    return {
        "source": SOURCE_TAG,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "documents": [
            {
                "doc_id": f"{SOURCE_TAG}_001",
                "url": LLMS_URL,
                "title": "Weaviate llms.txt (full corpus)",
                "content": content,
                "lang": "en",
                "source_tag": SOURCE_TAG,
            }
        ],
    }


def save_payload(payload: dict, path: Path) -> None:
    """Write JSON to disk, mkdir parent if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    logger.info("[END] save_payload path=%s size=%d", path, path.stat().st_size)


def main() -> int:
    """Entry point. Returns exit code 0=ok, 1=fail."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        content = fetch_llms_txt()
        payload = build_payload(content)
        save_payload(payload, OUTPUT_PATH)
        n_docs = len(payload["documents"])
        print(f"Wrote {n_docs} document(s) ({len(content):,} chars) to {OUTPUT_PATH}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
