from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class TextDocument:
    doc_id: str
    content: str
    source: str | None = None


class TextStore(ABC):
    @abstractmethod
    def ensure_ready(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def upsert(self, content: str, source: str | None = None) -> str:
        """Insert document if missing; return doc_id."""
        raise NotImplementedError

    @abstractmethod
    def get_many(self, doc_ids: list[str]) -> dict[str, TextDocument]:
        raise NotImplementedError

    @abstractmethod
    def count(self) -> int:
        raise NotImplementedError

