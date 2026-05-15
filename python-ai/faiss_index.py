"""
FAISS-backed in-memory vector index for simple RAG retrieval.

Key idea:
- We want cosine similarity search between embeddings.
- FAISS IndexFlatIP does *inner product* search.
- If we L2-normalize vectors, cosine(a, b) == dot(a_norm, b_norm).

So we normalize embeddings and use IndexFlatIP.
"""

from __future__ import annotations

import asyncio  # async lock for safe rebuilds
from dataclasses import dataclass  # convenient class for simple data containers
from typing import Sequence  # accept list/tuple/etc for documents

import faiss  # type: ignore  # FAISS library (vector index/search)
import numpy as np  # numeric arrays for FAISS input

from ollama_client import embeddings  # function that returns embedding vectors from Ollama


def _normalize(v: np.ndarray) -> np.ndarray:
    """Row-wise L2 normalize. Enables cosine via inner product."""
    n = np.linalg.norm(v, axis=1, keepdims=True) + 1e-12  # compute per-row L2 norms (avoid div-by-zero)
    return v / n  # scale each row to unit length


@dataclass
class SearchHit:
    """Single retrieval result."""
    content: str  # original document text
    score: float  # similarity score (cosine when normalized)


class FaissRagIndex:
    """
    In-memory FAISS index that stores:
    - the FAISS index (vectors)
    - the original documents (so we can return text)
    """

    def __init__(self) -> None:
        self._index: faiss.Index | None = None  # FAISS index instance after build()
        self._docs: list[str] = []  # original docs aligned with vectors in the index
        self._dim: int | None = None  # embedding dimension (set during build)
        self._lock = asyncio.Lock()  # prevent concurrent rebuilds

    @property
    def is_ready(self) -> bool:
        return self._index is not None and len(self._docs) > 0  # ready if index exists and has docs

    async def build(self, documents: Sequence[str]) -> None:
        """
        Build (or rebuild) the index from scratch.

        This calls Ollama embeddings for each document, so it can take time on startup.
        We embed sequentially to avoid sending too many concurrent requests to Ollama.
        """
        async with self._lock:
            self._docs = [str(d) for d in documents]  # coerce docs to strings
            if not self._docs:  # no docs -> reset state
                self._index = None  # clear index
                self._dim = None  # clear dimension
                return  # nothing else to do

            # Embed sequentially to avoid overwhelming Ollama on startup.
            vecs: list[list[float]] = []  # list of embedding vectors
            for doc in self._docs:  # loop through each document
                vecs.append(await embeddings(doc))  # request embedding from Ollama (await because network call)

            mat = np.array(vecs, dtype="float32")  # convert list[list[float]] -> float32 matrix (FAISS expects float32)
            mat = _normalize(mat)  # normalize for cosine similarity
            self._dim = int(mat.shape[1])  # record embedding dimension

            # Flat (exact) search by inner product. Good for small demos and clarity.
            idx = faiss.IndexFlatIP(self._dim)  # exact inner-product index (no clustering/IVF)
            idx.add(mat)  # add all document vectors to the index
            self._index = idx  # store the ready index

    async def search(self, query: str, top_k: int = 3) -> list[SearchHit]:
        """
        Search top_k most similar documents by cosine similarity.

        Returns a list of SearchHit(content, score). Score is cosine similarity (roughly -1..1).
        """
        if not self.is_ready:  # index wasn't built successfully
            return []  # return no hits

        # Embed the query, normalize, then search the FAISS index.
        qv = np.array([await embeddings(query)], dtype="float32")  # embed query into a 1xD matrix
        qv = _normalize(qv)  # normalize for cosine similarity

        assert self._index is not None  # type-safety: is_ready implies index exists
        scores, ids = self._index.search(qv, int(top_k))  # FAISS returns (scores, indices) arrays
        out: list[SearchHit] = []  # accumulate results
        for score, i in zip(scores[0].tolist(), ids[0].tolist()):  # iterate pairs for the single query row
            if i < 0 or i >= len(self._docs):  # FAISS uses -1 for empty results sometimes
                continue  # skip invalid indices
            out.append(SearchHit(content=self._docs[i], score=float(score)))  # map index back to document text
        return out  # return ranked hits
