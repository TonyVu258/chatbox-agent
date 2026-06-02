"""Hand-curated eval dataset.

Keep cases small and keywords low-noise so every failure is easy to attribute.
RAG cases reuse phrasing that is actually present in
`seed_embeddings.py::DOCUMENTS` so retrieval has a real chance to land.
"""

from __future__ import annotations

from .types import EvalCase

CASES: list[EvalCase] = [
    EvalCase(
        id="rag-react-keys",
        question="In React, why should keys in lists be stable identifiers?",
        expected_keywords=["stable", "reconcile"],
        category="rag",
        expected_tool="ragSearch",
    ),
    EvalCase(
        id="rag-jwt",
        question="What does a JWT payload contain and is it encrypted?",
        expected_keywords=["base64", "not encrypted"],
        category="rag",
        expected_tool="ragSearch",
    ),
    EvalCase(
        id="rag-usestate-paraphrase",
        question="When can I call useState? Does it work outside of components?",
        expected_keywords=["component", "hook|state"],
        category="rag",
        expected_tool="ragSearch",
    ),
    EvalCase(
        id="rag-oauth-vs-jwt",
        # KNOWN FAIL — embedding bottleneck, not an agent bug.
        # The OAuth seed doc ("OAuth is authorization delegation...") exists, but
        # nomic-embed-text scores "OAuth vs JWT" closer to HTTP/REST/React docs
        # than to either Auth doc, so retrieval never lands on the right snippet
        # (the model itself self-reports: "search results are about React and
        # HTTP/REST, not OAuth and JWT"). Pure vector search has a known blind
        # spot for entity-aware comparison queries. Revisit when we add either:
        #   - hybrid search (BM25 + vector)
        #   - query rewriting (split "OAuth vs JWT" into 2 separate searches)
        #   - a stronger embedding model
        question="What is the difference between OAuth and JWT in one sentence?",
        expected_keywords=["delegation", "signed"],
        category="rag",
        expected_tool="ragSearch",
    ),
    EvalCase(
        id="tool-math",
        question="What is 12 * (3 + 4)?",
        expected_keywords=["84"],
        category="tool",
        expected_tool="calculator",
    ),
    EvalCase(
        id="tool-math-decimal",
        question="Compute 2.5 * 4 + 0.5",
        expected_keywords=["10.5"],
        category="tool",
        expected_tool="calculator",
    ),
    EvalCase(
        id="tool-time-format",
        question="Give me the current time in ISO 8601 format.",
        expected_keywords=["t", ":"],
        category="tool",
        expected_tool="getCurrentTime",
    ),
    EvalCase(
        id="tool-time",
        question="What is the current UTC time? Mention UTC explicitly.",
        expected_keywords=["utc"],
        category="tool",
        expected_tool="getCurrentTime",
    ),
    EvalCase(
        id="chat-greet",
        question="Say hello in one short sentence.",
        expected_keywords=["hello"],
        category="chat",
        expected_tool="none",
    ),
    EvalCase(
        id="chat-thanks",
        question="Thanks for your help - please reply with one short polite sentence.",
        expected_keywords=["welcome|glad|pleasure"],
        category="chat",
        expected_tool="none",
    ),
    EvalCase(
        id="chat-vietnamese",
        question="Chào bạn, bạn có thể nói tiếng Việt không? Trả lời ngắn gọn.",
        expected_keywords=["có"],
        category="chat",
        expected_tool="none",
    ),
    EvalCase(
        id="rag-out-of-scope",
        question="What is the boiling point of mercury in Kelvin?",
        expected_keywords=["629"],
        category="rag",
        expected_tool="ragSearch",
    ),
    EvalCase(
        id="tool-multi-step",
        question="What is 5 factorial divided by 3?",
        expected_keywords=["40"],
        category="tool",
        expected_tool="calculator",
    ),
]