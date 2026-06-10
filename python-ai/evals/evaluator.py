"""Pass/fail judging and aggregate stats.

Design notes:
- Substring + lowercase matching is brittle (synonyms, paraphrases all fail)
  but transparent: every failure shows exactly which keywords were missed.
  We accept false negatives so the evaluator stays explainable.
- A keyword string MAY contain "|" to express synonym alternatives:
  e.g. "welcome|glad" matches if the answer contains either. List items
  outside any "|" still combine with AND (every item must match). This keeps
  strict-AND cases (`["base64", "not encrypted"]`) unaffected while letting
  soft cases like greetings accept paraphrases.
- `expected_tool` is intentionally informational in v1: we print it for
  visibility but do not gate pass/fail on tool routing. Many real failures
  are answer-quality issues even when the right tool was chosen.
- An agent error always fails the case, regardless of keyword overlap.
"""

from __future__ import annotations

from .types import AgentRunResult, EvalCase, EvalResult, Summary


def _keyword_matches(keyword: str, text_lower: str) -> bool:
    """Return True if ANY pipe-separated alternative is present in `text_lower`."""
    alts = [a.strip().lower() for a in keyword.split("|") if a.strip()]
    return any(a in text_lower for a in alts)


def judge(case: EvalCase, run: AgentRunResult) -> EvalResult:
    text = (run.final_answer or "").lower()
    matched: list[str] = []
    missing: list[str] = []
    for kw in case.expected_keywords:
        if _keyword_matches(kw, text):
            matched.append(kw)
        else:
            missing.append(kw)
    passed = run.error is None and not missing
    return EvalResult(
        case=case,
        run=run,
        passed=passed,
        matched_keywords=matched,
        missing_keywords=missing,
    )


def summarize(results: list[EvalResult]) -> Summary:
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    pass_rate = (100.0 * passed / total) if total else 0.0
    return Summary(
        total=total,
        passed=passed,
        failed=total - passed,
        pass_rate_pct=pass_rate,
        total_duration_ms=sum(r.run.duration_ms for r in results),
    )
