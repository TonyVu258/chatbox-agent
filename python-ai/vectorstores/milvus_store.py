from __future__ import annotations

import os
from typing import Any

from pymilvus import DataType, MilvusClient

from vectorstores.base import VectorHit, VectorStore

_PK_FIELD = "doc_id"
_VECTOR_FIELD = "vector"


class MilvusStore(VectorStore):
    def __init__(self) -> None:
        self._uri = os.getenv("MILVUS_URI", "http://milvus:19530")
        self._collection = os.getenv("MILVUS_COLLECTION", "documents")
        self._dim = int(os.getenv("VECTOR_DIM", "768"))
        self._client = MilvusClient(uri=self._uri)

    async def ensure_ready(self) -> None:
        if self._client.has_collection(self._collection):
            self._client.load_collection(self._collection)
            return
        schema = self._client.create_schema(auto_id=False, enable_dynamic_field=True)
        schema.add_field(
            field_name=_PK_FIELD,
            datatype=DataType.VARCHAR,
            max_length=64,
            is_primary=True,
        )
        schema.add_field(
            field_name=_VECTOR_FIELD,
            datatype=DataType.FLOAT_VECTOR,
            dim=self._dim,
        )
        index_params = self._client.prepare_index_params()
        index_params.add_index(
            field_name=_VECTOR_FIELD,
            index_type="AUTOINDEX",
            metric_type="COSINE",
        )
        self._client.create_collection(
            collection_name=self._collection,
            schema=schema,
            index_params=index_params,
        )
        self._client.load_collection(self._collection)

    async def upsert(
        self, doc_id: str, vector: list[float], payload: dict[str, Any] | None = None
    ) -> None:
        await self.ensure_ready()
        row: dict[str, Any] = {
            _PK_FIELD: doc_id,
            _VECTOR_FIELD: vector,
        }
        if payload:
            row.update(payload)
        self._client.upsert(
            collection_name=self._collection,
            data=[row],
        )

    async def delete(self, doc_id: str) -> None:
        await self.ensure_ready()
        self._client.delete(
            collection_name=self._collection,
            ids=[doc_id],
        )


    async def query(
        self, vector: list[float], top_k: int = 10, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]:
        await self.ensure_ready()
        filter_expr = _build_filter_expr(filters)
        res = self._client.search(
            collection_name=self._collection,
            anns_field=_VECTOR_FIELD,
            data=[vector],
            limit=int(top_k),
            filter=filter_expr,
            output_fields=["*"], # Return all fields
            search_params={"metric_type": "COSINE"},
            consistency_level="Strong",
        )
        # res shape: list[list[dict]] — outer 1 phần tử per query vector (ở đây 1 query).
        hits = res[0] if res else []
        return [
            VectorHit(
                doc_id=str(h.get("id")),
                score=float(h.get("distance", 0.0)),
                payload=_extract_payload(h),
            )
            for h in hits
        ]


def _build_filter_expr(filters: dict[str, Any] | None) -> str:
    """Convert flat dict sang Milvus expression string.

    Vd: {"source": "vi", "year": 2024} → 'source == "vi" && year == 2024'
    """
    if not filters:
        return ""
    parts: list[str] = []
    for key, value in filters.items():
        if isinstance(value, str):
            # Quote string + escape ngoặc kép.
            safe = value.replace('"', '\\"')
            parts.append(f'{key} == "{safe}"')
        elif isinstance(value, (int, float, bool)):
            parts.append(f"{key} == {value}")
        # Skip kiểu phức tạp (list/dict). Interface chưa cần.
    return " && ".join(parts)


def _extract_payload(hit: dict[str, Any]) -> dict[str, Any] | None:
    """Bóc dynamic fields ra dict thuần (loại bỏ id + vector)."""
    entity = hit.get("entity") or {}
    if not isinstance(entity, dict):
        return None
    payload = {k: v for k, v in entity.items() if k not in (_PK_FIELD, _VECTOR_FIELD)}
    return payload or None