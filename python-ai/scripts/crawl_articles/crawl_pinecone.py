"""Crawl Pinecone learn via sitemap — N articles with rate limiting.

Why filter /learn/: Pinecone has 1 flat sitemap mixing /blog/, /learn/, /community/, /research/, ...
We only want /learn/ (tutorial-style content on vector DBs) for RAG corpus quality.

Why trafilatura + bs4 hybrid: same reasoning as HF crawler.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import httpx
import trafilatura  # extracts main text from HTML (strips nav/footer/ads)
from bs4 import BeautifulSoup  # parses HTML/XML DOM (e.g. <title> tags)


SITEMAP_URL = "https://www.pinecone.io/sitemap.xml"
OUTPUT_PATH = Path("/data/articles/raw_pinecone.json")
LIMIT = int(os.getenv("PINECONE_LIMIT", "50"))
URL_PATTERN = "/learn/"
RATE_LIMIT_SEC = 2.0
TIMEOUT_S = 30
MIN_ARTICLE_CHARS = 200
SOURCE_TAG = "pinecone_learn"
USER_AGENT = "chatbox-rag-learning/0.1 (Tony, learning)"

# Sitemap XML mặc định namespace 'http://www.sitemaps.org/schemas/sitemap/0.9'.
# ElementTree đòi explicit namespace map → bind alias 'sm' để dùng trong XPath.
SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}

logger = logging.getLogger(__name__)


def fetch_sitemap_urls() -> list[str]:
    """Download sitemap.xml, return list of /learn/ article URLs (filtered)."""
    logger.info("[START] fetch_sitemap_urls url=%s pattern=%s", SITEMAP_URL, URL_PATTERN)
    try:
        response = httpx.get(
            SITEMAP_URL,
            timeout=TIMEOUT_S,
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
        root = ET.fromstring(response.text)
        urls = [
            loc.text
            for loc in root.findall("sm:url/sm:loc", SITEMAP_NS)
            if loc.text and URL_PATTERN in loc.text
        ]
        logger.info("[END] fetch_sitemap_urls count=%d", len(urls))
        return urls
    except (httpx.HTTPError, ET.ParseError) as exc:
        logger.error("[ERROR] fetch_sitemap_urls %s", exc)
        raise


def _extract_title(html: str) -> str:
    """Parse <title> tag, strip 'Pinecone' suffix. Returns 'Untitled' nếu miss."""
    soup = BeautifulSoup(html, "lxml")
    title_tag = soup.find("title")
    if title_tag is None:
        return "Untitled"
    title = title_tag.get_text().strip()
    return title.removesuffix(" | Pinecone").strip() or "Untitled"


def fetch_article(url: str) -> tuple[str | None, str | None]:
    """Fetch + extract 1 article. Return (title, clean_text) hoặc (None, None) on failure.

    KHÔNG raise — fail của 1 article không nên kill cả batch.
    """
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
    """Crawl N articles với rate limit. Return list of doc dicts (shared schema)."""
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
            "lang": "en",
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
        urls = fetch_sitemap_urls()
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
