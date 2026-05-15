from __future__ import annotations

from typing import Any

from ollama_client import embeddings
from textstores.base import TextStore
from vectorstores.base import VectorStore


async def rag_search(
    query: str,
    textstore: TextStore,
    vectorstore: VectorStore,
    top_k: int = 3,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {"query": "", "topK": 0, "results": []}

    q_vec = await embeddings(q)
    hits = await vectorstore.query(q_vec, top_k=top_k, filters=filters)
    rows = textstore.get_many([h.doc_id for h in hits])

    results: list[str] = []
    for h in hits:
        doc = rows.get(h.doc_id)
        if not doc:
            continue
        results.append(doc.content)

    return {"query": q, "topK": len(results), "results": results}

