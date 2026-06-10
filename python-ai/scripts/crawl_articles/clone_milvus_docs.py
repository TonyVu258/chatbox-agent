"""Fetch Milvus docs via GitHub tarball — multi-file RAG corpus.

Why tarball not git clone: 1 HTTP call, no git binary needed, no auth required.
Why tarball not GitHub API: API limited to 60 req/hour unauthenticated.
"""
from __future__ import annotations

import io
import json
import logging
import re
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import httpx


TARBALL_URL = "https://github.com/milvus-io/milvus-docs/archive/refs/heads/master.tar.gz"
OUTPUT_PATH = Path("/data/articles/raw_milvus.json")
TIMEOUT_S = 60
SOURCE_TAG = "milvus_docs"
TARGET_PATH_PREFIX = "site/en/"

# Frontmatter regex: matches '---\n...yaml...\n---\n<body>'
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n(.*)", re.DOTALL)
H1_RE = re.compile(r"^# (.+)", re.MULTILINE)

logger = logging.getLogger(__name__)


def download_tarball() -> bytes:
    """Download repo tarball as bytes (in memory, no disk write)."""
    logger.info("[START] download_tarball url=%s", TARBALL_URL)
    try:
        response = httpx.get(TARBALL_URL, timeout=TIMEOUT_S, follow_redirects=True)
        response.raise_for_status()
        logger.info("[END] download_tarball size_bytes=%d", len(response.content))
        return response.content
    except httpx.HTTPError as exc:
        logger.error("[ERROR] download_tarball %s", exc)
        raise


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Separate YAML frontmatter from body. Returns (metadata_dict, body_str).

    Markdown format:
        ---
        title: My Title
        id: foo-bar
        ---
        # H1
        Content here...
    """
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    fm_text, body = match.group(1), match.group(2)
    metadata: dict[str, str] = {}
    for line in fm_text.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        metadata[key.strip()] = value.strip().strip('"').strip("'")
    return metadata, body


def extract_documents(tar_bytes: bytes) -> list[dict]:
    """Walk tarball, parse each target .md file, return list of doc dicts.

    Filter rules (ORDER matters — cheap checks first):
    - Only files (not dirs)
    - Must end with .md
    - Path must contain TARGET_PATH_PREFIX
    - Skip empty files (size < 100 bytes likely placeholder)
    """
    logger.info("[START] extract_documents")
    docs: list[dict] = []
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tar:
        for member in tar:
            if not member.isfile():
                continue
            if not member.name.endswith(".md"):
                continue
            if TARGET_PATH_PREFIX not in member.name:
                continue
            if member.size < 100:
                continue

            f = tar.extractfile(member)
            if f is None:
                continue
            text = f.read().decode("utf-8", errors="replace")

            fm, body = parse_frontmatter(text)
            title = fm.get("title") or _extract_h1(body) or "Untitled"
            url = _build_github_url(member.name)
            docs.append({
                "doc_id": f"{SOURCE_TAG}_{len(docs) + 1:04d}",
                "url": url,
                "title": title,
                "content": body.strip(),
                "lang": "en",
                "source_tag": SOURCE_TAG,
            })
    logger.info("[END] extract_documents count=%d", len(docs))
    return docs


def _extract_h1(markdown: str) -> str | None:
    """Get first '# Heading' from markdown body, or None."""
    match = H1_RE.search(markdown)
    return match.group(1).strip() if match else None


def _build_github_url(tar_path: str) -> str:
    """Convert tarball path to public GitHub view URL.

    tar_path:  'milvus-docs-master/site/en/userGuide/collections/manage.md'
    return:    'https://github.com/milvus-io/milvus-docs/blob/master/site/en/userGuide/collections/manage.md'
    """
    repo_path = tar_path.removeprefix("milvus-docs-master/")
    return f"https://github.com/milvus-io/milvus-docs/blob/master/{repo_path}"


def build_payload(docs: list[dict]) -> dict:
    """Wrap docs list into shared schema."""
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
        tar_bytes = download_tarball()
        documents = extract_documents(tar_bytes)
        payload = build_payload(documents)
        save_payload(payload, OUTPUT_PATH)
        print(f"Wrote {len(documents)} document(s) to {OUTPUT_PATH}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
