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
        return {"query": "", "topK": 0, "results": [], "hits": []}

    q_vec = await embeddings(q)
    hits = await vectorstore.query(q_vec, top_k=top_k, filters=filters)
    rows = textstore.get_many([h.doc_id for h in hits])

    # We build two parallel lists in the loop below.
    #
    # `results: list[str]` is the legacy shape — content strings only. The agent loop
    # serializes this back to the LLM as "Tool result: ..." and any old caller that
    # only knows about `results` keeps working unchanged.
    #
    # `rich_hits: list[dict]` is the same retrieval data with extra fields the legacy
    # shape throws away:
    #   - doc_id: stable SQL id, lets callers join back to the textstore or de-duplicate
    #     across multiple ragSearch calls in one conversation.
    #   - score:  similarity from the vector backend (cosine for FAISS IP / Qdrant).
    #             Critical for spotting low-quality retrieval (e.g. eval prints score
    #             so you can catch "answered correctly despite junk top-k" cases).
    #   - source: free-form tag we attached at ingest time (e.g. "seed", "demo-jwt").
    #             Useful for filtering/grouping in debug UIs and eval reports.
    # Kept as a separate field instead of mutating `results` to avoid breaking the UI
    # and to make the contract additive (clients can ignore `hits` if they don't need it).
    results: list[str] = []
    rich_hits: list[dict[str, Any]] = []
    for h in hits:
        doc = rows.get(h.doc_id)
        if not doc:
            continue
        results.append(doc.content)
        rich_hits.append(
            {
                "doc_id": h.doc_id,
                "score": float(h.score),
                "content": doc.content,
                "source": doc.source,
            }
        )

    return {"query": q, "topK": len(results), "results": results, "hits": rich_hits}
