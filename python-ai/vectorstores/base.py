from __future__ import annotations  # allow using | in type hints on older runtimes

from abc import ABC, abstractmethod  # ABC = interface-like base class
from dataclasses import dataclass  # lightweight class for returning query hits
from typing import Any, Iterable  # Any for payloads, Iterable for bulk upsert


@dataclass(frozen=True)
class VectorHit:
    doc_id: str  # SQL document id (UUID as string)
    score: float  # similarity score (larger = more similar)
    payload: dict[str, Any] | None = None  # optional metadata returned by backend


class VectorStore(ABC):
    """
    Interface for vector backends.

    - doc_id is the SQL document ID (UUID as string).
    - vectors are list[float] (embedding vectors).
    """

    @abstractmethod
    async def upsert(
        self, doc_id: str, vector: list[float], payload: dict[str, Any] | None = None
    ) -> None:
        raise NotImplementedError  # subclasses implement actual storage

    @abstractmethod
    async def delete(self, doc_id: str) -> None:
        raise NotImplementedError  # suStreambclasses implement deletion

    @abstractmethod
    async def query(
        self, vector: list[float], top_k: int = 3, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]:
        raise NotImplementedError  # subclasses implement similarity search

    @abstractmethod
    async def ensure_ready(self) -> None:
        """Create collections/tables/index files if needed."""
        raise NotImplementedError  # subclasses implement one-time setup

    async def upsert_many(
        self,
        items: Iterable[tuple[str, list[float], dict[str, Any] | None]],
    ) -> None:
        for doc_id, vec, payload in items:  # iterate each (id, vector, payload)
            await self.upsert(doc_id, vec, payload)  # reuse single-item upsert

