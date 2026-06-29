"""Demo: PDF → unified JSON schema (unstructured data transformation).

Extracts text per page with PyMuPDF. Skips near-empty pages (covers, blanks).

Run:
    docker compose run --rm python-ai python /app/scripts/crawl_articles/load_pdf_demo.py

Env:
    PDF_INPUT   — path to PDF (default: Machine-Learning-Systems-Vol1.pdf)
    PDF_MAX_PAGES — 0 = all pages; N = first N pages only (quick test)
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import fitz  # PyMuPDF


INPUT_PATH = Path(
    os.getenv("PDF_INPUT", "/data/demo/Machine-Learning-Systems-Vol1.pdf")
)
OUTPUT_PATH = Path("/data/articles/raw_pdf_demo.json")
SOURCE_TAG = "pdf_mls_vol1"
MIN_PAGE_CHARS = 100

logger = logging.getLogger(__name__)


def _collapse_whitespace(text: str) -> str:
    """Normalize PDF line breaks and repeated spaces."""
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages(path: Path, max_pages: int) -> tuple[list[dict], dict]:
    """Open PDF, return (page_records, metadata)."""
    logger.info("[START] extract_pages path=%s", path)
    doc = fitz.open(path)
    meta = doc.metadata or {}
    title = (meta.get("title") or path.stem).strip()
    author = (meta.get("author") or "").strip()

    limit = doc.page_count if max_pages <= 0 else min(max_pages, doc.page_count)
    pages: list[dict] = []

    for page_idx in range(limit):
        raw = doc[page_idx].get_text("text")
        if not isinstance(raw, str):
            logger.debug("[SKIP] page=%d non-text payload", page_idx + 1)
            continue
        text = _collapse_whitespace(raw)
        if len(text) < MIN_PAGE_CHARS:
            logger.debug("[SKIP] page=%d chars=%d", page_idx + 1, len(text))
            continue
        pages.append({
            "page_num": page_idx + 1,
            "text": text,
            "title": title,
            "author": author,
        })

    doc.close()
    logger.info("[END] extract_pages kept=%d limit=%d", len(pages), limit)
    return pages, meta


def page_to_document(page: dict, file_stem: str) -> dict:
    """One PDF page → shared crawler document schema."""
    page_num = page["page_num"]
    book_title = page["title"]
    header = f"Book: {book_title}"
    if page.get("author"):
        header += f"\nAuthor: {page['author']}"
    content = f"{header}\nPage: {page_num}\n\n{page['text']}"

    return {
        "doc_id": f"{SOURCE_TAG}_p{page_num:04d}",
        "url": "",
        "title": f"{book_title} (p. {page_num})"[:200],
        "content": content,
        "lang": "en",
        "source_tag": SOURCE_TAG,
        "page_num": page_num,
        "author": page.get("author") or "",
    }


def build_payload(docs: list[dict], meta: dict) -> dict:
    return {
        "source": SOURCE_TAG,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "input_file": str(INPUT_PATH),
        "pdf_metadata": {
            "title": meta.get("title"),
            "author": meta.get("author"),
        },
        "documents": docs,
    }


def save_payload(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    logger.info("[END] save_payload path=%s size=%d", path, path.stat().st_size)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    max_pages = int(os.getenv("PDF_MAX_PAGES", "0"))
    try:
        if not INPUT_PATH.exists():
            logger.error("[ERROR] PDF not found: %s", INPUT_PATH)
            return 1

        pages, meta = extract_pages(INPUT_PATH, max_pages)
        docs = [page_to_document(p, INPUT_PATH.stem) for p in pages]
        save_payload(build_payload(docs, meta), OUTPUT_PATH)

        print(f"\nPDF transformation complete.")
        print(f"  Input : {INPUT_PATH}")
        print(f"  Output: {OUTPUT_PATH} ({len(docs)} page-documents)")
        if docs:
            print(f"\n  Example — {docs[0]['title']}")
            print(f"  {'-' * 50}")
            print(docs[0]["content"][:450] + "...")
            print(f"  {'-' * 50}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
