"""Pure dataclasses used by the eval pipeline.

Kept logic-free so dataset/runner/evaluator/entry-point can each own a single
responsibility without circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ExpectedTool = Literal["ragSearch", "calculator", "getCurrentTime", "none"]
Category = Literal["rag", "tool", "chat"]


@dataclass(frozen=True)
class EvalCase:
    """One scripted test case for the agent."""

    id: str
    question: str
    expected_keywords: list[str]
    category: Category
    expected_tool: ExpectedTool = "none"


@dataclass
class RetrievedDoc:
    """A single ragSearch hit captured during a run."""

    content: str
    score: float
    source: str | None = None


@dataclass
class AgentRunResult:
    """Everything we capture from running one EvalCase through the agent."""

    case_id: str
    final_answer: str = ""
    tools_used: list[str] = field(default_factory=list)
    retrieved_docs: list[RetrievedDoc] = field(default_factory=list)
    duration_ms: float = 0.0
    error: str | None = None


@dataclass
class EvalResult:
    """Outcome of judging a single case (pass/fail + which keywords matched)."""

    case: EvalCase
    run: AgentRunResult
    passed: bool
    matched_keywords: list[str]
    missing_keywords: list[str]


@dataclass
class Summary:
    """Aggregate stats printed at the end of the run."""

    total: int
    passed: int
    failed: int
    pass_rate_pct: float
    total_duration_ms: float
