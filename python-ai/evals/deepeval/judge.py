"""Ollama-as-judge LLM wrapper for DeepEval metrics.

DeepEval expects metrics to call an LLM via a `DeepEvalBaseLLM` subclass that
exposes sync (`generate`) and async (`a_generate`) methods. This wrapper bridges
that contract to our local Ollama service.

Default model: qwen2.5:7b — strong instruction-following and reliable JSON
output, both required by DeepEval metric prompts. Override per instance with
the `model` kwarg if you want to experiment with a different judge.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from deepeval.models.base_model import DeepEvalBaseLLM

class OllamaJudge(DeepEvalBaseLLM):
    """Calls Ollama /api/chat with deterministic setting for judging."""

    def __init__(self, model: str | None = None) -> None:
        # Allow per run override via env var so we can A/B different judges.
        # without editing code.
        self._model = model or os.getenv("DEEPEVAL_JUDGE_MODEL", "qwen2.5:7b")
        self._base_url = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/")

    def load_model(self) -> Any:
        # Ollama runs as a separate service; nothing to load in-process
        return None

    def generate(self, prompt: str) -> str:
        # Sync HTTP call. 120s timeout bacause judging can be slow for 7B model.
        with httpx.Client(timeout=120) as client:
            r = client.post(
                f"{self._base_url}/api/chat",
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                    "options": {
                        "temperature": 0,
                        "seed": 42,
                    },
                },
            )
            r.raise_for_status()
            return str(r.json().get("message", {}).get("content", ""))

    async def a_generate(self, prompt: str) -> str:
        # Async mirror - required by DeepEval's async-capable metrics.
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{self._base_url}/api/chat",
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                    "options": {
                        "temperature": 0;
                        "seed": 42,
                    },
                },
            )
            r.raise_for_status()
            return str(r.json().get("message", {}).get("content", ""))