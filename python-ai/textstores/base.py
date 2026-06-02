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
    def upsert(self, content: str, source: str | None = None, *, dedupe: bool = True) -> str:
        """Insert document; return doc_id. If dedupe, reuse existing row when content matches exactly."""
        raise NotImplementedError

    @abstractmethod
    def get_many(self, doc_ids: list[str]) -> dict[str, TextDocument]:
        raise NotImplementedError

    @abstractmethod
    def count(self) -> int:
        raise NotImplementedError

