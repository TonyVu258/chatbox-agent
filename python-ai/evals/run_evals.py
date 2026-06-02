"""Eval entry point.

Run with:
    cd python-ai && python -m evals.run_evals
or:
    docker compose exec -T python-ai python -m evals.run_evals

Sequential by design: parallel runs would hammer Ollama and skew timings.
"""

from __future__ import annotations

import asyncio
import os
import sys

# Pin deterministic sampling for eval runs. `setdefault` keeps any value the
# caller already exported (e.g. `OLLAMA_CHAT_TEMPERATURE=0.3 npm run eval`),
# which is useful when you intentionally want to probe flaky behaviour.
os.environ.setdefault("OLLAMA_CHAT_TEMPERATURE", "0.0")
os.environ.setdefault("OLLAMA_CHAT_SEED", "42")

from .dataset import CASES  # noqa: E402  (env must be set before agent imports)
from .evaluator import judge, summarize  # noqa: E402
from .runner import make_stores, run_case  # noqa: E402
from .types import EvalResult, Summary  # noqa: E402


def _truncate(text: str, max_len: int = 80) -> str:
    text = text.replace("\n", " ").strip()
    return text if len(text) <= max_len else text[: max_len - 1] + "\u2026"


def _format_tools(tools_used: list[str]) -> str:
    return ", ".join(tools_used) if tools_used else "none"


def _print_case(ev: EvalResult) -> None:
    """One PASS/FAIL header line + indented details."""
    tag = "PASS" if ev.passed else "FAIL"
    print(f"[{tag}] {ev.case.question}")

    matched = len(ev.matched_keywords)
    total = len(ev.case.expected_keywords)
    duration = int(round(ev.run.duration_ms))
    print(
        f"  Tool: {_format_tools(ev.run.tools_used)}"
        f"  | Time: {duration}ms"
        f"  | Keywords matched: {matched}/{total}"
    )

    if ev.run.retrieved_docs:
        top = ev.run.retrieved_docs[0]
        print(f'  Top doc (score={top.score:.2f}): "{_truncate(top.content)}"')

    if ev.missing_keywords:
        print(f"  Missing: {ev.missing_keywords}")

    # Surface the model's actual reply for any FAIL so the operator can decide
    # whether to broaden keywords, fix the prompt, or chase a retrieval bug.
    if not ev.passed and ev.run.final_answer:
        print(f'  Answer: "{_truncate(ev.run.final_answer, 200)}"')

    if ev.run.error:
        print(f"  Error: {ev.run.error}")


def _print_summary(s: Summary) -> None:
    """Aggregate report at the end."""
    seconds = s.total_duration_ms / 1000.0
    print("---")
    print(
        f"Total: {s.total}"
        f" | Passed: {s.passed}"
        f" | Failed: {s.failed}"
        f" | Pass rate: {s.pass_rate_pct:.1f}%"
        f" | Total time: {seconds:.1f}s"
    )


async def _run_all() -> list[EvalResult]:
    textstore, vectorstore = make_stores()
    textstore.ensure_ready()
    await vectorstore.ensure_ready()

    results: list[EvalResult] = []
    for case in CASES:
        run = await run_case(case, textstore, vectorstore)
        ev = judge(case, run)
        _print_case(ev)
        results.append(ev)
    return results


async def main() -> int:
    print(f"Running {len(CASES)} eval case(s)...\n")
    results = await _run_all()
    print()
    _print_summary(summarize(results))
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
