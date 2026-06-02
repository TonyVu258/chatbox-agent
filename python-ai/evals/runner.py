"""Runs a single EvalCase through the real agent and captures observations.

Design notes:
- We consume `run_agent_stream(...)` (the streaming generator) instead of the
  non-stream `run_agent(...)`. The streaming version is the only path that
  emits `tool_call` and `tool_result` events, which we need to capture
  retrieved docs and the tool routing decision.
- `token` events are intentionally ignored. We only judge the assembled
  `final` reply for keyword presence.
- This module is transport-free: it never touches HTTP, SSE wire format, or
  printing. That keeps it easy to unit-test or swap later.
"""

from __future__ import annotations

import time
from typing import Any

from agent_logic import run_agent_stream
from textstores.base import TextStore
from textstores.factory import create_textstore
from vectorstores.base import VectorStore
from vectorstores.factory import create_vectorstore

from .types import AgentRunResult, EvalCase, RetrievedDoc


def make_stores() -> tuple[TextStore, VectorStore]:
    """Single place to instantiate stores so eval matches production wiring."""
    return create_textstore(), create_vectorstore()


def _collect_rag_hits(payload: dict[str, Any]) -> list[RetrievedDoc]:
    """Extract `hits[]` from a ragSearch tool_result payload (added in rag_service.py)."""
    output = payload.get("output") or {}
    if not isinstance(output, dict):
        return []
    raw = output.get("hits") or []
    docs: list[RetrievedDoc] = []
    for hit in raw:
        if not isinstance(hit, dict):
            continue
        docs.append(
            RetrievedDoc(
                content=str(hit.get("content", "")),
                score=float(hit.get("score", 0.0) or 0.0),
                source=hit.get("source"),
            )
        )
    return docs


async def run_case(
    case: EvalCase, textstore: TextStore, vectorstore: VectorStore
) -> AgentRunResult:
    """Run one case end-to-end; never raises (errors recorded on the result)."""
    started = time.perf_counter()
    result = AgentRunResult(case_id=case.id)

    try:
        async for event_name, payload in run_agent_stream(
            case.question, textstore, vectorstore
        ):
            if event_name == "tool_call":
                result.tools_used.append(str(payload.get("tool", "")))
            elif event_name == "tool_result":
                if payload.get("tool") == "ragSearch":
                    result.retrieved_docs.extend(_collect_rag_hits(payload))
            elif event_name == "final":
                result.final_answer = str(payload.get("reply", ""))
            elif event_name == "error":
                result.error = str(payload.get("message", "unknown error"))
                break
    except Exception as e:  # defensive: agent should not raise, but eval must keep going
        result.error = f"{type(e).__name__}: {e}"

    result.duration_ms = (time.perf_counter() - started) * 1000.0
    return result
