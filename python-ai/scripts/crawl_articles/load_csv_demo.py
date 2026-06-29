"""Demo: Movie CSV → unified JSON schema (structured data transformation).

Run:
    docker compose run --rm python-ai python /app/scripts/crawl_articles/load_csv_demo.py

Input:  /data/demo/mymoviedb.csv  (override with CSV_INPUT env)
Output: /data/articles/raw_csv_demo.json
"""
from __future__ import annotations

import csv
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


INPUT_PATH = Path(os.getenv("CSV_INPUT", "/data/demo/mymoviedb.csv"))
OUTPUT_PATH = Path("/data/articles/raw_csv_demo.json")
SOURCE_TAG = "csv_mymoviedb"
MIN_CONTENT_CHARS = 40

REQUIRED_COLUMNS = (
    "Release_Date",
    "Title",
    "Overview",
    "Original_Language",
    "Genre",
)

logger = logging.getLogger(__name__)


def load_csv_rows(path: Path) -> list[dict[str, str]]:
    """Read movie CSV into list of row dicts."""
    logger.info("[START] load_csv_rows path=%s", path)
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("CSV has no header row")
        missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing:
            raise ValueError(f"CSV missing columns: {missing}")
        rows = [dict(row) for row in reader]
    logger.info("[END] load_csv_rows count=%d", len(rows))
    return rows


def _strip_row(row: dict[str, str]) -> dict[str, str]:
    return {k: (v or "").strip() for k, v in row.items()}


def row_to_content(row: dict[str, str]) -> str:
    """Movie row → prose. Overview is the main semantic field for RAG."""
    return (
        f"Title: {row['Title']}\n"
        f"Release Date: {row['Release_Date']}\n"
        f"Genre: {row['Genre']}\n"
        f"Language: {row['Original_Language']}\n"
        f"Rating: {row.get('Vote_Average', 'N/A')} "
        f"({row.get('Vote_Count', '0')} votes)\n"
        f"Overview: {row['Overview']}"
    )


def transform_row(row: dict[str, str], seq: int) -> dict:
    """One CSV row → one document in the shared crawler schema."""
    content = row_to_content(row)
    if len(content) < MIN_CONTENT_CHARS:
        raise ValueError("content too short")
    return {
        "doc_id": f"csv_movie_{seq:04d}",
        "url": row.get("Poster_Url", ""),
        "title": row["Title"][:200],
        "content": content,
        "lang": row["Original_Language"],
        "source_tag": SOURCE_TAG,
        "genre": row["Genre"],
        "release_date": row["Release_Date"],
    }


def transform_all(rows: list[dict[str, str]]) -> list[dict]:
    docs: list[dict] = []
    for i, raw in enumerate(rows, start=1):
        row = _strip_row(raw)
        if not row.get("Title") or not row.get("Overview"):
            continue
        try:
            docs.append(transform_row(row, i))
        except ValueError:
            logger.warning("[SKIP] row=%d reason=content_too_short", i)
    return docs


def build_payload(docs: list[dict]) -> dict:
    return {
        "source": SOURCE_TAG,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "input_file": str(INPUT_PATH),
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
    try:
        if not INPUT_PATH.exists():
            logger.error("[ERROR] input not found: %s", INPUT_PATH)
            return 1

        rows = load_csv_rows(INPUT_PATH)
        docs = transform_all(rows)
        save_payload(build_payload(docs), OUTPUT_PATH)

        print(f"\nTransformation complete.")
        print(f"  Input : {INPUT_PATH} ({len(rows)} CSV rows)")
        print(f"  Output: {OUTPUT_PATH} ({len(docs)} documents)")
        if docs:
            print(f"\n  Example — {docs[0]['title'][:60]}")
            print(f"  {'-' * 50}")
            print(docs[0]["content"][:400] + ("..." if len(docs[0]["content"]) > 400 else ""))
            print(f"  {'-' * 50}")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
