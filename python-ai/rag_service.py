from __future__ import annotations

from typing import Any

from ollama_client import embeddings
from textstores.base import TextStore
from vectorstores.base import VectorHit, VectorStore


async def rag_search(
    query: str,
    textstore: TextStore,
    vectorstore: VectorStore,
    top_k: int = 3,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {"query": "", "topK": 0, "results": [], "hits": []}

    q_vec = await embeddings(q)
    hits = await vectorstore.query(q_vec, top_k=top_k, filters=filters)

    # Hybrid resolution path:
    #   1. If backend already returns content in payload (Milvus dynamic fields):
    #      use payload directly — no textstore roundtrip needed.
    #   2. Otherwise (FAISS / Qdrant without payload): fall back to textstore.get_many.
    # This keeps the function backend-agnostic and avoids the textstore-sync bug
    # where Milvus ingestion writes chunks but textstore is empty.
    needs_textstore_ids = [h.doc_id for h in hits if not _has_payload_content(h)]
    rows = textstore.get_many(needs_textstore_ids) if needs_textstore_ids else {}

    results: list[str] = []
    rich_hits: list[dict[str, Any]] = []
    for h in hits:
        content, source, extras = _resolve_hit_content(h, rows)
        if content is None:
            continue
        results.append(content)
        rich_hits.append(
            {
                "doc_id": h.doc_id,
                "score": float(h.score),
                "content": content,
                "source": source,
                **extras,
            }
        )

    return {"query": q, "topK": len(results), "results": results, "hits": rich_hits}


def _has_payload_content(hit: VectorHit) -> bool:
    """True if backend embedded full content in payload (Milvus path)."""
    return bool(hit.payload and hit.payload.get("content"))


def _resolve_hit_content(
    hit: VectorHit,
    textstore_rows: dict[str, Any],
) -> tuple[str | None, str | None, dict[str, Any]]:
    """Return (content, source, extras) — extras may include title/url/lang/source_tag.

    Priority: payload (Milvus dynamic fields) > textstore (legacy FAISS/Qdrant).
    """
    if _has_payload_content(hit):
        payload = hit.payload or {}
        extras = {
            k: payload[k]
            for k in ("title", "url", "lang", "source_tag")
            if k in payload
        }
        return (
            str(payload["content"]),
            payload.get("source_tag") or payload.get("source"),
            extras,
        )

    doc = textstore_rows.get(hit.doc_id)
    if not doc:
        return None, None, {}
    return doc.content, doc.source, {}
