"""Chunking strategies for plain text — one module, multiple algorithms."""
from __future__ import annotations

import re
from typing import Callable

CHUNK_SIZE = 500
OVERLAP = 50
DOCUMENT_MAX = 8000


def chunk_fixed_overlap(
    text: str,
    size: int = CHUNK_SIZE,
    overlap: int = OVERLAP,
) -> list[str]:
    """Fixed character windows with overlap (chatbox default)."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    step = size - overlap
    chunks: list[str] = []
    for start in range(0, len(text), step):
        piece = text[start : start + size].strip()
        if piece:
            chunks.append(piece)
        if start + size >= len(text):
            break
    return chunks


def chunk_document(text: str, max_chars: int = DOCUMENT_MAX) -> list[str]:
    """One chunk per document when it fits; otherwise single oversized chunk (demo limit)."""
    text = text.strip()
    if not text:
        return []
    return [text] if len(text) <= max_chars else [text]


def chunk_structural_markdown(text: str, max_chars: int = CHUNK_SIZE) -> list[str]:
    """Split on markdown ## headings; sub-split large sections with fixed overlap."""
    text = text.strip()
    if not text:
        return []
    parts = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    chunks: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) <= max_chars:
            chunks.append(part)
        else:
            chunks.extend(chunk_fixed_overlap(part, max_chars, OVERLAP))
    return chunks


def chunk_paragraph_pack(text: str, max_chars: int = CHUNK_SIZE) -> list[str]:
    """Merge paragraphs until max_chars; never cut inside a paragraph."""
    text = text.strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return []
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        candidate = f"{buf}\n\n{para}".strip() if buf else para
        if len(candidate) <= max_chars:
            buf = candidate
            continue
        if buf:
            chunks.append(buf)
        if len(para) <= max_chars:
            buf = para
        else:
            chunks.extend(chunk_fixed_overlap(para, max_chars, OVERLAP))
            buf = ""
    if buf:
        chunks.append(buf)
    return chunks


def chunk_recursive(
    text: str,
    max_chars: int = CHUNK_SIZE,
    separators: tuple[str, ...] = ("\n\n", "\n", ". ", " "),
) -> list[str]:
    """Try coarse separators first, then finer, then fixed overlap."""

    def _split(segment: str, sep_idx: int) -> list[str]:
        segment = segment.strip()
        if not segment:
            return []
        if len(segment) <= max_chars:
            return [segment]
        if sep_idx >= len(separators):
            return chunk_fixed_overlap(segment, max_chars, OVERLAP)
        sep = separators[sep_idx]
        if sep not in segment:
            return _split(segment, sep_idx + 1)
        parts = segment.split(sep)
        out: list[str] = []
        buf = ""
        for i, part in enumerate(parts):
            piece = part.strip()
            if not piece:
                continue
            suffix = sep if i < len(parts) - 1 else ""
            unit = f"{piece}{suffix}"
            candidate = f"{buf}{unit}" if buf else unit
            if len(candidate) <= max_chars:
                buf = candidate
            else:
                if buf:
                    out.extend(_split(buf, sep_idx + 1))
                buf = unit
        if buf:
            out.extend(_split(buf, sep_idx + 1))
        return out

    return _split(text, 0)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def chunk_semantic(
    text: str,
    max_chars: int = CHUNK_SIZE,
    embed_fn: Callable[[str], list[float]] | None = None,
    similarity_threshold: float = 0.55,
) -> list[str]:
    """Merge adjacent sentences while embedding similarity stays high (needs embed_fn)."""
    text = text.strip()
    if not text:
        return []
    if embed_fn is None:
        return chunk_paragraph_pack(text, max_chars)

    sentences = _split_sentences(text)
    if not sentences:
        return []
    if len(sentences) == 1:
        return sentences if len(sentences[0]) <= max_chars else chunk_fixed_overlap(text, max_chars, OVERLAP)

    vectors = [embed_fn(s) for s in sentences]
    chunks: list[str] = []
    buf = sentences[0]
    for i in range(1, len(sentences)):
        sim = _cosine(vectors[i - 1], vectors[i])
        candidate = f"{buf} {sentences[i]}".strip()
        if sim >= similarity_threshold and len(candidate) <= max_chars:
            buf = candidate
            continue
        chunks.append(buf)
        buf = sentences[i]
        if len(buf) > max_chars:
            chunks.extend(chunk_fixed_overlap(buf, max_chars, OVERLAP))
            buf = ""
    if buf:
        chunks.append(buf)
    return chunks


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
