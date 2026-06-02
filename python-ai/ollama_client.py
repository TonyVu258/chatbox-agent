"""
Minimal async client for talking to an Ollama server.

We keep this file small on purpose so the rest of the code can call:
- embeddings(prompt)  -> list[float]
- chat(messages)      -> str

Config (env):
- OLLAMA_BASE_URL: base URL to Ollama (default: http://ollama:11434)
- OLLAMA_TIMEOUT_S: request timeout in seconds (default: 30)
- OLLAMA_EMBED_MODEL: embeddings model (default: nomic-embed-text)
- OLLAMA_CHAT_MODEL: chat model (default: llama3.2)
- OLLAMA_CHAT_TEMPERATURE: sampling temperature (default: unset -> Ollama default ~0.8)
- OLLAMA_CHAT_SEED: integer RNG seed for reproducible output (default: unset)
"""

from __future__ import annotations

import json  # parse NDJSON lines for streaming responses
import os  # read env vars (OLLAMA_BASE_URL, model names, timeouts)
from collections.abc import AsyncIterator  # type for async generators
from typing import Any, TypedDict  # typing helpers for response parsing

import httpx  # async HTTP client


def _base_url() -> str:
    """Return Ollama base URL without trailing slash."""
    raw = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434").strip()  # read base URL or default
    return raw.rstrip("/")  # avoid double slashes when we append /api/...


def _timeout() -> float:
    """Timeout (seconds) for outbound HTTP calls to Ollama."""
    try:
        return float(os.getenv("OLLAMA_TIMEOUT_S", "30").strip())  # env is string -> float seconds
    except Exception:
        return 30.0  # fallback if env is missing or invalid


class OllamaChatMessage(TypedDict):
    """Message format expected by Ollama /api/chat."""
    role: str  # "system" | "user" | "assistant"
    content: str  # plain text content for that role


def _chat_options() -> dict[str, Any]:
    """Build Ollama `options` block from env vars.

    Only env vars that are explicitly set are forwarded; everything else is
    omitted so Ollama keeps its built-in defaults. This lets eval scripts
    pin determinism (temperature=0, seed=42) without changing chat UI behaviour.
    """
    opts: dict[str, Any] = {}
    temp = os.getenv("OLLAMA_CHAT_TEMPERATURE", "").strip()
    if temp:
        try:
            opts["temperature"] = float(temp)
        except ValueError:
            pass  # ignore malformed env value rather than crashing the request
    seed = os.getenv("OLLAMA_CHAT_SEED", "").strip()
    if seed:
        try:
            opts["seed"] = int(seed)
        except ValueError:
            pass
    return opts


async def embeddings(prompt: str, model: str | None = None) -> list[float]:
    """
    Generate an embedding vector for `prompt`.

    Calls: POST {OLLAMA_BASE_URL}/api/embeddings
    Returns: list[float] (embedding vector)
    """
    m = model or os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")  # pick embedding model
    url = f"{_base_url()}/api/embeddings"  # build full endpoint URL
    async with httpx.AsyncClient(timeout=_timeout()) as client:  # create a short-lived HTTP client
        r = await client.post(url, json={"model": m, "prompt": prompt})  # send POST with JSON body
        r.raise_for_status()  # raise exception if HTTP status is 4xx/5xx
        data: dict[str, Any] = r.json()  # parse JSON response into a dict
    emb = data.get("embedding")  # pull embedding field from response
    if not isinstance(emb, list) or any(not isinstance(x, (int, float)) for x in emb):  # validate type
        raise ValueError("Invalid embedding response from Ollama.")  # fail fast if response shape is wrong
    return [float(x) for x in emb]  # normalize to list[float]


async def chat(messages: list[OllamaChatMessage], model: str | None = None) -> str:
    """
    Send a chat request to Ollama and return the assistant message text.

    Calls: POST {OLLAMA_BASE_URL}/api/chat
    """
    m = model or os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")  # pick chat model
    url = f"{_base_url()}/api/chat"  # build full endpoint URL
    body: dict[str, Any] = {"model": m, "messages": messages, "stream": False}
    options = _chat_options()
    if options:
        body["options"] = options
    async with httpx.AsyncClient(timeout=_timeout()) as client:  # create a short-lived HTTP client
        r = await client.post(url, json=body)  # send POST with JSON body
        r.raise_for_status()  # raise exception if HTTP status is 4xx/5xx
        data: dict[str, Any] = r.json()  # parse JSON response
    msg = data.get("message") or {}  # Ollama returns {"message": {...}}
    content = msg.get("content")  # assistant text content
    return str(content or "")  # always return a string


async def chat_stream(
    messages: list[OllamaChatMessage], model: str | None = None
) -> AsyncIterator[str]:
    """
    Stream chat tokens from Ollama.

    Calls: POST {OLLAMA_BASE_URL}/api/chat with stream=true

    Yields:
      - text deltas (best-effort): each yielded chunk is additional text produced so far

    Notes:
    - Ollama's streaming responses are JSON objects per line (NDJSON style).
    - Each object may contain a partial `message.content`.
    """

    m = model or os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")  # pick chat model
    url = f"{_base_url()}/api/chat"  # build full endpoint URL
    body: dict[str, Any] = {"model": m, "messages": messages, "stream": True}
    options = _chat_options()
    if options:
        body["options"] = options
    async with httpx.AsyncClient(timeout=_timeout()) as client:  # create a short-lived HTTP client
        async with client.stream(  # open a streaming HTTP request
            "POST",  # HTTP method
            url,  # endpoint URL
            json=body,  # streaming JSON body (may include sampling options)
        ) as r:
            r.raise_for_status()  # raise exception if HTTP status is 4xx/5xx

            async for line in r.aiter_lines():  # iterate NDJSON lines from the server
                if not line:  # skip empty keepalive lines
                    continue
                try:
                    data = json.loads(line)  # each line should be a JSON object
                except Exception:
                    # If a line isn't JSON, ignore it (robustness).
                    continue

                # Typical chunk: {"message":{"role":"assistant","content":"..."},"done":false,...}
                msg = data.get("message") or {}  # chunk's partial message
                content = msg.get("content")  # partial text delta
                if content:  # only yield when we actually got new text
                    yield str(content)  # stream delta text to caller

                if data.get("done") is True:  # Ollama signals the end of stream
                    break  # stop yielding
