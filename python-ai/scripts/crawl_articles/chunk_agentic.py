"""Agentic chunking — LLM decides passage boundaries for RAG."""
from __future__ import annotations

import json
import logging
import re
from typing import Callable

from chunk_strategies import CHUNK_SIZE, OVERLAP, chunk_fixed_overlap, chunk_paragraph_pack

AGENTIC_INPUT_MAX = 3200
HARD_CHUNK_MAX = 650
MIN_CHUNK_CHARS = 150

logger = logging.getLogger(__name__)

_AGENTIC_PROMPT = """You are a RAG chunking agent. Split SOURCE TEXT into retrieval-friendly passages.

Rules:
- One topic per chunk; each chunk must stand alone for search
- Target 250-500 characters (hard max 650, minimum 150)
- Keep original wording (no summary)
- Headings (##) must stay WITH the body text below them — never a heading-only chunk
- Keep list intros with their bullets (e.g. "Recommend X when:" + the bullet list together)
- Do not merge unrelated sections

Return ONLY valid JSON with this shape:
{"chunks": ["passage one", "passage two"]}

SOURCE TEXT:
"""


def _strip_json_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_agentic_response(raw: str) -> list[str]:
    """Parse LLM JSON response into chunk strings."""
    cleaned = _strip_json_fence(raw)
    data: object
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        obj_match = re.search(r"\{[\s\S]*\}", cleaned)
        arr_match = re.search(r"\[[\s\S]*\]", cleaned)
        if obj_match:
            data = json.loads(obj_match.group())
        elif arr_match:
            data = {"chunks": json.loads(arr_match.group())}
        else:
            raise ValueError("no JSON object in agent response") from None

    chunks = data.get("chunks") if isinstance(data, dict) else data
    if not isinstance(chunks, list):
        raise ValueError("agent response missing chunks list")

    out: list[str] = []
    for item in chunks:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict):
            text = item.get("content") or item.get("text")
            if isinstance(text, str) and text.strip():
                out.append(text.strip())
    if not out:
        raise ValueError("agent returned empty chunks")
    return out


def _needs_merge(chunk: str, min_chars: int) -> bool:
    """True when chunk is too small or heading-only to embed usefully."""
    stripped = chunk.strip()
    if len(stripped) < min_chars:
        return True
    lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    if len(lines) == 1 and re.match(r"^#+\s", lines[0]):
        return True
    if re.match(r"^#+\s", stripped) and len(stripped) < 80:
        return True
    return False


def _merge_tiny_chunks(chunks: list[str], min_chars: int = MIN_CHUNK_CHARS) -> list[str]:
    """Glue undersized chunks onto neighbors — fixes heading-only LLM output."""
    if not chunks:
        return []
    merged: list[str] = []
    i = 0
    while i < len(chunks):
        buf = chunks[i].strip()
        i += 1
        while i < len(chunks) and _needs_merge(buf, min_chars):
            buf = f"{buf}\n\n{chunks[i].strip()}"
            i += 1
        if merged and _needs_merge(buf, min_chars):
            merged[-1] = f"{merged[-1]}\n\n{buf}"
        else:
            merged.append(buf)
    return merged


def _agentic_one_call(
    section: str,
    chat_fn: Callable[[str], str],
    max_chars: int,
) -> list[str]:
    """Ask the LLM to chunk one section; fallback to paragraph_pack on failure."""
    logger.info("[START] _agentic_one_call chars=%d", len(section))
    prompt = f"{_AGENTIC_PROMPT}{section}"
    try:
        raw = chat_fn(prompt)
        chunks = _parse_agentic_response(raw)
    except Exception as exc:
        logger.warning("[ERROR] _agentic_one_call %s — fallback paragraph_pack", exc)
        return chunk_paragraph_pack(section, max_chars)

    bounded: list[str] = []
    for chunk in chunks:
        if len(chunk) <= int(max_chars * 1.3):
            bounded.append(chunk)
        else:
            bounded.extend(chunk_fixed_overlap(chunk, max_chars, OVERLAP))
    logger.info("[END] _agentic_one_call chunks=%d", len(bounded))
    return bounded


def _section_windows(section: str, window_max: int) -> list[str]:
    """Split an oversized section into paragraph-bounded windows for the LLM."""
    if len(section) <= window_max:
        return [section]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", section) if p.strip()]
    windows: list[str] = []
    buf = ""
    for para in paragraphs:
        candidate = f"{buf}\n\n{para}".strip() if buf else para
        if len(candidate) <= window_max:
            buf = candidate
            continue
        if buf:
            windows.append(buf)
        if len(para) <= window_max:
            buf = para
        else:
            windows.extend(chunk_fixed_overlap(para, window_max, OVERLAP))
            buf = ""
    if buf:
        windows.append(buf)
    return windows


def chunk_agentic(
    text: str,
    max_chars: int = CHUNK_SIZE,
    chat_fn: Callable[[str], str] | None = None,
) -> list[str]:
    """LLM-driven chunking; falls back to structural markdown without chat_fn."""
    text = text.strip()
    if not text:
        return []
    if chat_fn is None:
        from chunk_strategies import chunk_structural_markdown
        return chunk_structural_markdown(text, max_chars)

    sections = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    if not sections or (len(sections) == 1 and not text.startswith("##")):
        sections = [text]

    all_chunks: list[str] = []
    for section in sections:
        section = section.strip()
        if not section:
            continue
        if len(section) <= max_chars:
            all_chunks.append(section)
            continue
        for window in _section_windows(section, AGENTIC_INPUT_MAX):
            all_chunks.extend(_agentic_one_call(window, chat_fn, max_chars))

    final: list[str] = []
    for chunk in all_chunks:
        if len(chunk) > HARD_CHUNK_MAX:
            final.extend(chunk_fixed_overlap(chunk, max_chars, OVERLAP))
        else:
            final.append(chunk)
    return _merge_tiny_chunks(final)
