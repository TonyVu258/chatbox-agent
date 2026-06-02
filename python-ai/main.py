"""
FastAPI entrypoint for the Python AI service (Option A: local text store).

Endpoints:
- GET  /health         : smoke test
- POST /agent          : non-stream agent (debug/fallback)
- POST /agent/stream   : SSE stream of agent progress + output
- POST /admin/ingest   : ingest text -> embeddings -> vector upsert
- POST /rag/search     : direct retrieval (embed -> vector -> fetch text)
- GET  /debug/state    : show counts + backend config (for verification)
"""

from __future__ import annotations  # allow modern type annotations without runtime issues

import json  # encode SSE payloads as JSON strings
import os  # read env vars (e.g. OLLAMA_BASE_URL)
from collections.abc import AsyncIterator  # async generator type for streaming

from fastapi import FastAPI  # FastAPI app framework
from fastapi.responses import StreamingResponse  # return a streaming HTTP response (SSE)
from pydantic import BaseModel, Field  # validate request/response JSON schemas

from agent_logic import run_agent, run_agent_stream  # agent loop (non-stream + stream)
from ollama_client import embeddings  # embed text for ingestion
from rag_service import rag_search as rag_search_pipeline  # retrieval pipeline
from textstores.factory import create_textstore  # local sqlite by default
from vectorstores.factory import create_vectorstore  # faiss persist / qdrant


app = FastAPI(title="python-ai", version="0.1.0")  # create the web API application
textstore = create_textstore()
vectorstore = create_vectorstore()


@app.on_event("startup")
async def _startup() -> None:
    # Ensure stores are ready. Vectorstore may still work lazily, but we prefer to fail early.
    try:
        textstore.ensure_ready()
        await vectorstore.ensure_ready()
        print("[python-ai] stores ready")
    except Exception as e:
        print("[python-ai] startup init failed:", str(e))


@app.get("/health")
async def health() -> dict[str, object]:
    """Basic health info for debugging container connectivity."""

    return {  # JSON response body
        "ok": True,  # basic liveness signal
        "text_backend": os.getenv("TEXT_BACKEND", "sqlite"),
        "text_count": textstore.count(),
        "vector_backend": os.getenv("VECTOR_BACKEND", "faiss"),
        "ollama_base_url": os.getenv("OLLAMA_BASE_URL", ""),  # show which Ollama base URL is in use
    }


class AgentRequest(BaseModel):
    """Request schema for POST /agent (matches what Next.js sends)."""

    message: str = Field(..., min_length=1)  # user's text message (required)


class AgentResponse(BaseModel):
    """Response schema for POST /agent (matches what Next.js expects)."""

    reply: str


@app.post("/agent", response_model=AgentResponse)
async def agent(req: AgentRequest) -> AgentResponse:
    """
    Agent endpoint.

    - Calls Ollama chat
    - Interprets "TOOL: ... / INPUT: ..." blocks (calculator/time/ragSearch)
    - Returns the final natural-language reply
    """

    reply = await run_agent(req.message, textstore, vectorstore)  # run non-stream agent loop (single response)
    return AgentResponse(reply=reply)  # wrap output in typed response model


def _sse(event: str, data: object) -> str:
    """
    Format one SSE message.

    SSE frame format:
      event: <name>
      data: <json>

    (blank line)
    """

    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"  # serialize one SSE frame


@app.post("/agent/stream")
async def agent_stream(req: AgentRequest):
    """
    Streaming agent endpoint (SSE).

    This streams progress events (thought/tool_call/tool_result) plus output tokens.
    """

    async def gen() -> AsyncIterator[str]:  # async generator that yields SSE frames
        async for event_name, payload in run_agent_stream(req.message, textstore, vectorstore):  # stream events from agent loop
            yield _sse(event_name, payload)  # convert each event to SSE wire format

    return StreamingResponse(gen(), media_type="text/event-stream")  # return SSE response to the client


class RagSearchRequest(BaseModel):
    """Schema for direct retrieval debugging."""

    query: str = Field(..., min_length=1)  # search query text (required)
    topK: int = Field(3, ge=1, le=20)  # number of docs to return (bounded)


@app.post("/rag/search")
async def rag_search(req: RagSearchRequest) -> dict[str, object]:
    """Direct retrieval endpoint (no agent loop)."""

    return await rag_search_pipeline(req.query, textstore, vectorstore, top_k=req.topK)


class IngestItem(BaseModel):
    content: str = Field(..., min_length=1)
    source: str | None = None


class IngestRequest(BaseModel):
    items: list[IngestItem] = Field(..., min_length=1)
    dedupe: bool = Field(
        True,
        description="If false, always insert new rows (even when content matches an existing document).",
    )


@app.post("/admin/ingest")
async def ingest(req: IngestRequest) -> dict[str, object]:
    ids: list[str] = []
    for item in req.items:
        doc_id = textstore.upsert(item.content, source=item.source, dedupe=req.dedupe)
        vec = await embeddings(item.content)
        await vectorstore.upsert(doc_id, vec, payload={"source": item.source} if item.source else None)
        ids.append(doc_id)
    return {"ok": True, "count": len(ids), "ids": ids}


@app.get("/debug/state")
async def debug_state() -> dict[str, object]:
    extra: dict[str, object] = {}
    if hasattr(vectorstore, "debug_state"):
        extra = getattr(vectorstore, "debug_state")()  # type: ignore[assignment]
    return {
        "text_count": textstore.count(),
        "vector_backend": os.getenv("VECTOR_BACKEND", "faiss"),
        "vector_extra": extra,
    }
