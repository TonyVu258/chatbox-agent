"""Read chunked.json → embed each chunk via Ollama → batch insert into Milvus.

Pipeline:
1. Load chunks (from chunk_articles.py output)
2. Drop + recreate Milvus collection (clean slate by default)
3. Embed sequentially (Ollama serializes internally — parallel doesn't help)
4. Insert in batches of 100 rows (vs 1 row each = ~100x faster)
5. Print stats

Why pymilvus direct (not MilvusStore): batch insert needed for 6K+ chunks.
MilvusStore.upsert() = single-row API for runtime app. Bulk loading is different concern.

Env vars:
- MILVUS_URI (default: http://milvus:19530)
- MILVUS_COLLECTION (default: documents)
- OLLAMA_EMBED_MODEL (default: nomic-embed-text)
- VECTOR_DIM (default: 768)
- RECREATE_COLLECTION (default: true — drop existing)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

from pymilvus import DataType, MilvusClient

# Mount: ./python-ai:/app → ollama_client.py at /app/ollama_client.py
sys.path.insert(0, "/app")
from ollama_client import embeddings  # noqa: E402


INPUT_PATH = Path("/data/articles/chunked.json")
COLLECTION_NAME = os.getenv("MILVUS_COLLECTION", "documents")
MILVUS_URI = os.getenv("MILVUS_URI", "http://milvus:19530")
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
VECTOR_DIM = int(os.getenv("VECTOR_DIM", "768"))
RECREATE = os.getenv("RECREATE_COLLECTION", "true").lower() == "true"
BATCH_SIZE = 100

logger = logging.getLogger(__name__)


def setup_collection(client: MilvusClient) -> None:
    """Create or recreate the documents collection with schema + COSINE index."""
    if client.has_collection(COLLECTION_NAME):
        if RECREATE:
            logger.info("[SETUP] dropping existing collection=%s", COLLECTION_NAME)
            client.drop_collection(COLLECTION_NAME)
        else:
            logger.info("[SETUP] reusing existing collection=%s", COLLECTION_NAME)
            client.load_collection(COLLECTION_NAME)
            return

    logger.info("[SETUP] creating collection=%s dim=%d", COLLECTION_NAME, VECTOR_DIM)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=True)
    schema.add_field("doc_id", DataType.VARCHAR, max_length=128, is_primary=True)
    schema.add_field("vector", DataType.FLOAT_VECTOR, dim=VECTOR_DIM)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="vector",
        index_type="AUTOINDEX",
        metric_type="COSINE",
    )
    client.create_collection(
        collection_name=COLLECTION_NAME,
        schema=schema,
        index_params=index_params,
    )
    client.load_collection(COLLECTION_NAME)


async def embed_all(chunks: list[dict]) -> list[list[float]]:
    """Embed all chunks sequentially. Returns parallel list of vectors."""
    logger.info("[START] embed_all count=%d model=%s", len(chunks), EMBED_MODEL)
    vectors: list[list[float]] = []
    start = time.time()
    for i, chunk in enumerate(chunks, start=1):
        if i % 100 == 0:
            elapsed = time.time() - start
            rate = i / elapsed if elapsed > 0 else 0
            eta = (len(chunks) - i) / rate if rate > 0 else 0
            logger.info(
                "[EMBED] %d/%d (%.1f/s, eta=%.0fs)",
                i, len(chunks), rate, eta,
            )
        vec = await embeddings(chunk["content"], model=EMBED_MODEL)
        vectors.append(vec)
    logger.info("[END] embed_all duration=%.1fs", time.time() - start)
    return vectors


def batch_insert(client: MilvusClient, chunks: list[dict], vectors: list[list[float]]) -> None:
    """Insert chunks + vectors into Milvus in batches of BATCH_SIZE."""
    if len(chunks) != len(vectors):
        raise ValueError(f"chunks/vectors mismatch: {len(chunks)} vs {len(vectors)}")

    logger.info("[START] batch_insert total=%d batch_size=%d", len(chunks), BATCH_SIZE)
    start = time.time()
    for batch_start in range(0, len(chunks), BATCH_SIZE):
        batch_end = min(batch_start + BATCH_SIZE, len(chunks))
        rows = [
            {
                "doc_id": chunks[i]["chunk_id"],   # PK = chunk_id (unique per chunk)
                "vector": vectors[i],
                "parent_doc_id": chunks[i]["parent_doc_id"],
                "chunk_idx": chunks[i]["chunk_idx"],
                "source_tag": chunks[i]["source_tag"],
                "url": chunks[i]["url"],
                "title": chunks[i]["title"],
                "lang": chunks[i]["lang"],
                "content": chunks[i]["content"],
            }
            for i in range(batch_start, batch_end)
        ]
        client.insert(collection_name=COLLECTION_NAME, data=rows)
        logger.info("[INSERT] batch %d-%d / %d", batch_start, batch_end, len(chunks))
    logger.info("[END] batch_insert duration=%.1fs", time.time() - start)


def verify(client: MilvusClient) -> None:
    """Print collection stats + sample query."""
    client.flush(collection_name=COLLECTION_NAME)
    stats = client.get_collection_stats(COLLECTION_NAME)
    print(f"\nCollection '{COLLECTION_NAME}' stats: {stats}")


async def main_async() -> int:
    """Async entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        with INPUT_PATH.open(encoding="utf-8") as f:
            data = json.load(f)
        chunks = data["chunks"]
        logger.info("[LOAD] %d chunks from %s", len(chunks), INPUT_PATH)

        client = MilvusClient(uri=MILVUS_URI)
        setup_collection(client)

        vectors = await embed_all(chunks)
        batch_insert(client, chunks, vectors)
        verify(client)

        print(f"\n✓ Done. {len(chunks)} chunks indexed in Milvus collection '{COLLECTION_NAME}'.")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc, exc_info=True)
        return 1


def main() -> int:
    return asyncio.run(main_async())


if __name__ == "__main__":
    sys.exit(main())
