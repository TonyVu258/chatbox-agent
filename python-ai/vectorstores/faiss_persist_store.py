from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import faiss  # type: ignore
import numpy as np

from vectorstores.base import VectorHit, VectorStore


def _normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=1, keepdims=True) + 1e-12
    return v / n


class FaissPersistStore(VectorStore):
    def __init__(self) -> None:
        self._path = Path(os.getenv("FAISS_PATH", "/data/faiss/index.bin"))
        self._map_path = self._path.with_suffix(".json")
        self._index: faiss.Index | None = None
        self._doc_ids: list[str] = []
        self._dim: int | None = None

    async def ensure_ready(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists() and self._map_path.exists():
            self._index = faiss.read_index(str(self._path))
            self._doc_ids = json.loads(self._map_path.read_text("utf8"))
            self._dim = int(self._index.d)
            return
        self._index = None
        self._doc_ids = []
        self._dim = None

    async def upsert(
        self, doc_id: str, vector: list[float], payload: dict[str, Any] | None = None
    ) -> None:
        await self.ensure_ready()
        vec = _normalize(np.array([vector], dtype="float32"))
        dim = int(vec.shape[1])
        if self._index is None:
            self._index = faiss.IndexFlatIP(dim)
            self._dim = dim
        elif self._dim is not None and self._dim != dim:
            raise ValueError(f"FAISS dim mismatch: expected {self._dim}, got {dim}")

        # naive upsert: delete+rebuild if exists
        if doc_id in self._doc_ids:
            await self.delete(doc_id)

        assert self._index is not None
        self._index.add(vec)
        self._doc_ids.append(doc_id)
        faiss.write_index(self._index, str(self._path))
        self._map_path.write_text(json.dumps(self._doc_ids), "utf8")

    async def delete(self, doc_id: str) -> None:
        await self.ensure_ready()
        if self._index is None or doc_id not in self._doc_ids:
            return
        dim = self._dim or int(self._index.d)
        i = self._doc_ids.index(doc_id)
        self._doc_ids.pop(i)
        if self._index.ntotal > 0:
            mat = faiss.vector_to_array(self._index.xb).reshape(-1, dim).astype("float32")
        else:
            mat = np.zeros((0, dim), dtype="float32")
        if i < mat.shape[0]:
            mat = np.delete(mat, i, axis=0)
        self._index = faiss.IndexFlatIP(dim)
        if mat.shape[0] > 0:
            self._index.add(mat)
        faiss.write_index(self._index, str(self._path))
        self._map_path.write_text(json.dumps(self._doc_ids), "utf8")

    async def query(
        self, vector: list[float], top_k: int = 3, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]:
        await self.ensure_ready()
        if self._index is None or not self._doc_ids:
            return []
        q = _normalize(np.array([vector], dtype="float32"))
        scores, ids = self._index.search(q, int(top_k))
        out: list[VectorHit] = []
        for score, i in zip(scores[0].tolist(), ids[0].tolist()):
            if i < 0 or i >= len(self._doc_ids):
                continue
            out.append(VectorHit(doc_id=self._doc_ids[i], score=float(score)))
        return out

    def debug_state(self) -> dict[str, object]:
        return {
            "backend": "faiss",
            "path": str(self._path),
            "count": len(self._doc_ids),
            "dim": self._dim,
        }

