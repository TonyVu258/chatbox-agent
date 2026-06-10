"""System prompts for the agent.

Two styles are provided so they can be A/B tested against the eval set:
- "english"  : plain English bullet rules
- "symbolic" : ASCII logical operators (=>, &, |, !)

Both styles share the same `_SCAFFOLDING` (tool list, tool-call format, and a
specific description of what is in the ragSearch knowledge base) so only the
*rules* differ. This keeps the comparison clean: any pass-rate gap is
attributable to rule syntax, not to differences in tool descriptions or
available context.

Design note: rules are deliberately kept short. Long directive prompts cause
small models (e.g. llama3.2 3B) to spam tool calls; minimal rules + a precise
tool description in the scaffolding consistently beat verbose IF/THEN rules.

Select via env var:
    OLLAMA_CHAT_PROMPT_STYLE=english|symbolic   (default: english)
"""

from __future__ import annotations

import os

# Scaffolding is intentionally identical for both styles. Changing this affects
# every variant; rule wording changes belong in the _RULES_* constants below.
_SCAFFOLDING = """
You are an AI agent.

Tools available:
- calculator(expression: string)
- getCurrentTime()
- ragSearch(query: string)
    -> Searches a curated knowledge base of short technical notes about:
       React, Next.js (App Router), HTTP/REST, Auth (JWT, OAuth),
       Postgres, Supabase, Vector search & RAG, Docker, Git, CSS/Tailwind.

When you call a tool, respond EXACTLY in this format (nothing else):

TOOL: calculator
INPUT: {"expression": "2+3*4"}

TOOL: getCurrentTime
INPUT: {}

TOOL: ragSearch
INPUT: {"query": "keywords or question"}
""".strip()


# Rules are intentionally minimal. llama3.2 (3B) over-follows long directive
# prompts and falls into multi-tool spam loops. Keeping rules short lets the
# improved tool descriptions in `_SCAFFOLDING` (especially the ragSearch KB
# listing) do most of the steering, without overriding the model's natural
# "decide when enough info has been gathered" behaviour learned in pretraining.
_RULES_ENGLISH = """
Rules:
- Do not explain when calling tool
- Only call tool when necessary
- After ragSearch, write a complete answer from the passages (do not just list titles)
- Otherwise respond normally
""".strip()


# Mirrors _RULES_ENGLISH semantics using ASCII logical operators. Kept just as
# minimal so length is not a confounding variable when comparing the two styles.
_RULES_SYMBOLIC = """
Rules:
- call(tool) => only TOOL/INPUT, no explanation
- !necessary => !call(tool)
- otherwise => respond normally
""".strip()


def get_system_prompt() -> str:
    """Return the active system prompt based on `OLLAMA_CHAT_PROMPT_STYLE`.

    Unknown / empty values fall back to "english" so a misconfigured env never
    leaves the agent without instructions.
    """
    style = os.getenv("OLLAMA_CHAT_PROMPT_STYLE", "english").strip().lower()
    rules = _RULES_SYMBOLIC if style == "symbolic" else _RULES_ENGLISH
    return f"{_SCAFFOLDING}\n\n{rules}"
