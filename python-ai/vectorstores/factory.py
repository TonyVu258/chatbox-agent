from __future__ import annotations

import os

from vectorstores.base import VectorStore


def create_vectorstore() -> VectorStore:
    backend = (os.getenv("VECTOR_BACKEND") or "faiss").strip().lower()
    if backend == "faiss":
        from vectorstores.faiss_persist_store import FaissPersistStore

        return FaissPersistStore()
    if backend == "qdrant":
        from vectorstores.qdrant_store import QdrantStore

        return QdrantStore()
    raise ValueError(f"Unsupported VECTOR_BACKEND={backend!r}")

