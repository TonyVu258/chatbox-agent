from __future__ import annotations

import os
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from vectorstores.base import VectorHit, VectorStore


class QdrantStore(VectorStore):
    def __init__(self) -> None:
        self._url = os.getenv("QDRANT_URL", "http://qdrant:6333")
        self._collection = os.getenv("QDRANT_COLLECTION", "documents")
        self._dim = int(os.getenv("VECTOR_DIM", "768"))
        self._client = QdrantClient(url=self._url)

    async def ensure_ready(self) -> None:
        cols = self._client.get_collections().collections
        if any(c.name == self._collection for c in cols):
            return
        self._client.create_collection(
            collection_name=self._collection,
            vectors_config=qm.VectorParams(size=self._dim, distance=qm.Distance.COSINE),
        )

    async def upsert(
        self, doc_id: str, vector: list[float], payload: dict[str, Any] | None = None
    ) -> None:
        await self.ensure_ready()
        self._client.upsert(
            collection_name=self._collection,
            points=[qm.PointStruct(id=doc_id, vector=vector, payload=payload or {})],
        )

    async def delete(self, doc_id: str) -> None:
        await self.ensure_ready()
        self._client.delete(
            collection_name=self._collection,
            points_selector=qm.PointIdsList(points=[doc_id]),
        )

    async def query(
        self, vector: list[float], top_k: int = 3, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]:
        await self.ensure_ready()
        qfilter: qm.Filter | None = None
        if filters:
            must: list[qm.FieldCondition] = []
            for k, v in filters.items():
                must.append(qm.FieldCondition(key=str(k), match=qm.MatchValue(value=v)))
            qfilter = qm.Filter(must=must)
        # qdrant-client >=1.10 deprecated `search()` — dùng `query_points()` thay thế.
        res = self._client.query_points(
            collection_name=self._collection,
            query=vector,
            limit=int(top_k),
            query_filter=qfilter,
            with_payload=True,
        )
        return [
            VectorHit(doc_id=str(p.id), score=float(p.score), payload=(p.payload or None))
            for p in res.points
        ]

    def debug_state(self) -> dict[str, object]:
        try:
            info = self._client.get_collection(self._collection)
            points = int(getattr(info, "points_count", 0) or 0)
        except Exception:
            points = 0
        return {
            "backend": "qdrant",
            "url": self._url,
            "collection": self._collection,
            "dim": self._dim,
            "points": points,
        }

