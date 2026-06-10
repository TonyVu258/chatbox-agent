"""Run AnswerRelevancyMetric on a small slice of the handwritten dataset.

Reuses `runner.run_case()` so the agent path is exactly the same as the
handwritten eval — only the *judge* differs. Output: per-case score (0-1) plus
the judge's reasoning, then a one-line summary.
"""

from __future__ import annotations

import asyncio
import sys

from deepeval.metrics import AnswerRelevancyMetric
from deepeval.test_case import LLMTestCase

from ..dataset import CASES
from ..runner import run_case, make_stores
from .judge import OllamaJudgeL