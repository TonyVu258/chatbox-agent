"""Crawl Viblo by 8 tags — Vietnamese tech blog with pagination + dedupe.

Why multi-tag: 1 post xuất hiện trên nhiều tag pages → dedupe across tags = critical.
Why HTML scrape (not XML): Viblo's robots.txt blocks /*.xml và /*.json.
Why per-tag pagination: mỗi tag có ~20 posts/page, 3 pages = ~60 posts/tag.

After dedupe across 8 tags: ~150-200 unique URLs (high overlap giữa related tags).
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import trafilatura  # extracts main text from HTML (strips nav/footer/ads)
from bs4 import BeautifulSoup  # parses HTML/XML DOM (e.g. <title> tags)


# 8 tags chính cho domain AI/RAG/Vector DB (60% VN coverage cho corpus)
TAGS = [
    "vector-database",
    "embedding",
    "milvus",
    "llm",
    "rag",
    "langchain",
    "ai-agent",
    "ollama",
]
TAG_BASE = "https://viblo.asia/tags/{tag}?page={page}"
ARTICLE_BASE = "https://viblo.asia"

PAGES_PER_TAG = int(os.getenv("VIBLO_PAGES_PER_TAG", "3"))
LIMIT = int(os.getenv("VIBLO_LIMIT", "150"))
RATE_LIMIT_SEC = 2.0
TIMEOUT_S = 30
MIN_ARTICLE_CHARS = 500  # Vietnamese articles ngắn hơn EN → ngưỡng thấp hơn HF/Pinecone (200)

OUTPUT_PATH = Path("/data/articles/raw_viblo.json")
SOURCE_TAG = "viblo"
USER_AGENT = "chatbox-rag-learning/0.1 (Tony, learning)"

# Spam filter — Viblo tag pages khá sạch nhưng vẫn defense-in-depth
SPAM_KEYWORDS = ("buy-verified", "buy-old", "skrill", "casino", "viagra")

logger = logging.getLogger(__name__)


def _is_spam(url: str) -> bool:
    """Heuristic spam check by URL keywords."""
    return any(kw in url.lower() for kw in SPAM_KEYWORDS)


def fetch_tag_urls(tag: str, max_pages: int) -> set[str]:
    """Fetch article URLs from N pages of 1 tag. Returns set (auto-dedupe trong tag)."""
    urls: set[str] = set()
    for page in range(1, max_pages + 1):
        page_url = TAG_BASE.format(tag=tag, page=page)
        try:
            response = httpx.get(
                page_url,
                timeout=TIMEOUT_S,
                headers={"User-Agent": USER_AGENT},
            )
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "lxml") 
            # Article links: <a href="/p/{slug}">
            for link in soup.find_all("a", href=True):
                href = link.get("href")
                if not isinstance(href, str) or not href.startswith("/p/"):
                    continue
                full_url = f"{ARTICLE_BASE}{href}"
                if not _is_spam(full_url):
                    urls.add(full_url)
        except httpx.HTTPError as exc:
            logger.warning("[SKIP] tag=%s page=%d reason=%s", tag, page, exc)
        time.sleep(RATE_LIMIT_SEC)
    return urls


def collect_all_urls(tags: list[str], pages_per_tag: int) -> list[str]:
    """Fetch URLs from all tags, dedupe across tags. Returns sorted list."""
    logger.info("[START] collect_all_urls tags=%d pages=%d", len(tags), pages_per_tag)
    all_urls: set[str] = set()
    for i, tag in enumerate(tags, start=1):
        logger.info("[TAG %d/%d] fetching tag=%s", i, len(tags), tag)
        before = len(all_urls)
        tag_urls = fetch_tag_urls(tag, pages_per_tag)
        all_urls.update(tag_urls)
        new_count = len(all_urls) - before
        logger.info(
            "[TAG] tag=%s page_urls=%d total_unique=%d new_added=%d",
            tag, len(tag_urls), len(all_urls), new_count,
        )
    logger.info("[END] collect_all_urls total_unique=%d", len(all_urls))
    return sorted(all_urls)


def _extract_title(html: str) -> str:
    """Parse <title> tag. Viblo title KHÔNG có suffix → trả raw."""
    soup = BeautifulSoup(html, "lxml") 
    title_tag = soup.find("title")  # <title> tag in the HTML document
    if title_tag is None:
        return "Untitled"
    title = title_tag.get_text().strip()
    # Viblo đôi khi có suffix " - Viblo" hoặc " | Viblo"
    title = title.removesuffix(" - Viblo").removesuffix(" | Viblo").strip()
    return title or "Untitled"


def fetch_article(url: str) -> tuple[str | None, str | None]:
    """Fetch + extract 1 article. Returns (title, clean_text) hoặc (None, None) on failure."""
    try:
        response = httpx.get(
            url,
            timeout=TIMEOUT_S,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        response.raise_for_status()
        html = response.text
        text = trafilatura.extract(html, include_comments=False, include_tables=True)
        if not text or len(text) < MIN_ARTICLE_CHARS:
            logger.warning("[SKIP] url=%s reason=too_short", url)
            return None, None
        return _extract_title(html), text
    except httpx.HTTPError as exc:
        logger.warning("[SKIP] url=%s reason=%s", url, exc)
        return None, None


def crawl_articles(urls: list[str], limit: int) -> list[dict]:
    """Crawl N articles với rate limit. Returns list of doc dicts (shared schema, lang=vi)."""
    target = min(len(urls), limit)
    logger.info("[START] crawl_articles target=%d", target)

    docs: list[dict] = []
    for i, url in enumerate(urls[:limit], start=1):
        if i % 10 == 0:
            logger.info("[PROGRESS] %d/%d (got=%d)", i, target, len(docs))

        title, text = fetch_article(url)
        if title is None or text is None:
            continue

        docs.append({
            "doc_id": f"{SOURCE_TAG}_{len(docs) + 1:04d}",
            "url": url,
            "title": title,
            "content": text,
            "lang": "vi",
            "source_tag": SOURCE_TAG,
        })
        time.sleep(RATE_LIMIT_SEC)

    skipped = target - len(docs)
    logger.info("[END] crawl_articles got=%d skipped=%d", len(docs), skipped)
    return docs


def build_payload(docs: list[dict]) -> dict:
    """Wrap docs vào shared schema."""
    return {
        "source": SOURCE_TAG,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "documents": docs,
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
        urls = collect_all_urls(TAGS, PAGES_PER_TAG)
        docs = crawl_articles(urls, LIMIT)
        payload = build_payload(docs)
        save_payload(payload, OUTPUT_PATH)
        print(f"Wrote {len(docs)} document(s) to {OUTPUT_PATH}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
