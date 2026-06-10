"""
Agent/tool-loop implementation (Python).

This mirrors the previous TypeScript behaviour in `app/api/agent/route.ts`:
- Ask the model to either answer normally OR request a tool via a strict text format.
- If a tool is requested, run it and feed the result back to the model.
- Repeat for a small number of steps to avoid infinite loops.

Supported tools:
- calculator(expression)
- getCurrentTime()
- ragSearch(query) -> uses the FAISS RAG index
"""

from __future__ import annotations

import json  # parse/format tool payloads and tool results as JSON
import os  # read DEBUG_AGENT flag from env
from collections.abc import AsyncIterator  # type for async streaming generators
from datetime import datetime, timezone  # time tool uses UTC ISO timestamps
from typing import Any, Literal, TypedDict  # typed payloads for SSE events

from textstores.base import TextStore  # text source-of-truth (local sqlite in Option A)
from vectorstores.base import VectorStore  # vector backend interface (faiss persist / qdrant)
from ollama_client import OllamaChatMessage, chat, chat_stream  # call Ollama chat (non-stream + stream)
from prompts import get_system_prompt  # single source of truth for the system prompt (english|symbolic)
from rag_service import rag_search  # retrieval pipeline: embed -> vector -> fetch text


def _debug_enabled() -> bool:
    """Enable verbose logs when DEBUG_AGENT=1."""
    return os.getenv("DEBUG_AGENT", "0") == "1"  # simple env flag check


def _parse_tool_block(text: str) -> tuple[str, dict[str, Any]] | None:
    """
    Parse an assistant response that requests a tool call.

    Expected format (exactly like the TS version):
      TOOL: ragSearch
      INPUT: {"query":"..."}

    If the format isn't present, return None (meaning: it's a normal answer).
    """
    tool: str | None = None  # will hold the tool name if found
    input_line: str | None = None  # will hold the JSON payload line if found
    for raw in text.splitlines():  # scan assistant output line-by-line
        line = raw.strip()  # remove whitespace
        if not line:  # skip blank lines
            continue
        if line.lower().startswith("tool:"):  # tool name line
            tool = line.split(":", 1)[1].strip()  # take everything after "TOOL:"
            continue
        if line.lower().startswith("input:"):  # payload line
            input_line = line.split(":", 1)[1].strip()  # take everything after "INPUT:"
            break  # payload is expected once, so we stop scanning

    if not tool:  # no TOOL line -> not a tool call
        return None  # treat as normal assistant answer

    payload: dict[str, Any] = {}  # default empty payload
    if input_line:  # if INPUT line exists
        try:
            payload = json.loads(input_line)  # parse JSON into dict
        except Exception:
            return None  # invalid JSON -> treat as normal answer
    return tool, payload  # tool call parsed successfully


def _calculator(expression: str) -> dict[str, Any]:
    """
    Safe arithmetic evaluator (no eval()).

    Allowed characters:
    - digits, decimal point
    - whitespace
    - operators: + - * / and parentheses
    """
    import re  # regex used for validation/tokenization

    s = re.sub(r"\s+", "", expression or "")  # remove whitespace
    if not s:  # empty after trimming
        return {"ok": False, "error": "Empty expression"}  # signal error to caller
    if re.search(r"[^0-9\.\+\-\*\/\(\)]", s):  # validate allowed characters only
        return {"ok": False, "error": "Invalid character (only digits, ., + - * / and parentheses are allowed)"}  # error

    # Shunting-yard algorithm: convert expression -> RPN -> evaluate.
    def tokenize(expr: str) -> list[str]:
        tokens: list[str] = []  # output token list
        i = 0  # current index in the string
        while i < len(expr):  # scan through the whole expression
            c = expr[i]  # current character
            if c in "+-*/()":  # operator/paren token
                tokens.append(c)  # add single-char token
                i += 1  # advance by 1 char
                continue
            if c.isdigit() or c == ".":  # start of a number token
                j = i  # scan forward to the end of the number
                while j < len(expr) and (expr[j].isdigit() or expr[j] == "."):
                    j += 1  # consume digits/dots
                tokens.append(expr[i:j])  # add full number token
                i = j  # jump to end of number token
                continue
            return []  # unknown token -> invalid
        return tokens  # return list of tokens

    prec = {"+": 1, "-": 1, "*": 2, "/": 2}  # operator precedence table

    def to_rpn(tokens: list[str]) -> list[str] | None:
        out: list[str] = []  # output queue (RPN)
        ops: list[str] = []  # operator stack
        prev: str | None = None  # track previous token type for unary +/- detection
        for t in tokens:  # process each token
            if t and (t[0].isdigit() or t[0] == "."):  # number token
                out.append(t)  # output numbers directly
                prev = "num"  # update state
                continue
            if t in "+-*/":  # operator token
                # unary +/- handling: convert "-x" into "0 - x"
                if prev in (None, "op", "(") and t in "+-":
                    out.append("0")  # inject leading 0 for unary operator
                while ops and ops[-1] in "+-*/" and prec[ops[-1]] >= prec[t]:  # pop higher/equal precedence ops
                    out.append(ops.pop())  # move op from stack to output
                ops.append(t)  # push current operator
                prev = "op"  # update state
                continue
            if t == "(":  # open parenthesis
                ops.append(t)  # push to stack
                prev = "("  # update state
                continue
            if t == ")":  # close parenthesis
                while ops and ops[-1] != "(":  # pop until matching "("
                    out.append(ops.pop())
                if not ops or ops[-1] != "(":  # no matching "("
                    return None  # invalid expression
                ops.pop()  # discard "("
                prev = ")"  # update state
                continue
            return None  # unknown token
        while ops:  # drain remaining operators
            if ops[-1] in "()":  # unmatched parenthesis
                return None
            out.append(ops.pop())  # pop operator to output
        return out  # return RPN list

    def eval_rpn(rpn: list[str]) -> float | None:
        st: list[float] = []  # value stack
        for t in rpn:  # evaluate tokens in RPN order
            if t and (t[0].isdigit() or t[0] == "."):  # number token
                try:
                    st.append(float(t))  # push numeric value
                except Exception:
                    return None  # invalid float
                continue
            if t in "+-*/":  # operator token
                if len(st) < 2:  # need two operands
                    return None
                b = st.pop()  # right operand
                a = st.pop()  # left operand
                if t == "+":  # addition
                    st.append(a + b)
                elif t == "-":  # subtraction
                    st.append(a - b)
                elif t == "*":  # multiplication
                    st.append(a * b)
                else:  # division
                    if b == 0:  # prevent divide-by-zero
                        return None
                    st.append(a / b)
                continue
            return None  # unknown token
        return st[0] if len(st) == 1 else None  # final stack must contain exactly one value

    toks = tokenize(s)  # split string into tokens
    rpn = to_rpn(toks)  # convert tokens to Reverse Polish Notation
    if not rpn:  # conversion failed -> invalid expression
        return {"ok": False, "error": "Invalid expression"}
    val = eval_rpn(rpn)  # evaluate RPN expression
    if val is None:  # evaluation failed
        return {"ok": False, "error": "Invalid expression"}
    return {"ok": True, "result": val}  # success result payload


def _format_tool_result_for_model(tool: str, payload: dict[str, Any], result: Any) -> str:
    """Build the assistant-facing 'Tool result: ...' message.

    Raw JSON dumps confuse small models. llama3.2 3B has been observed to
    hallucinate `"The current time is 12:00 PM"` after receiving a calculator
    result of `{"ok": true, "result": 10.5}` -- the JSON structural noise (`ok`,
    `result`, braces) distracts it from the actual value. Plain-language framing
    per tool keeps the result salient.

    For ragSearch we also flatten to plain text: when JSON contains both `title`
    and `content` fields, llama3.2 latches onto the short title and just lists
    them instead of synthesizing content. Plain-text layout with content first
    + title as attribution fixes this.
    """
    if tool == "calculator" and isinstance(result, dict) and result.get("ok"):
        expr = str(payload.get("expression", "")).strip()
        value = result.get("result")
        return f"Tool result: {expr} = {value}" if expr else f"Tool result: {value}"
    if tool == "getCurrentTime" and isinstance(result, dict) and result.get("time"):
        return f"Tool result: The current UTC time is {result['time']}"
    if tool == "ragSearch" and isinstance(result, dict):
        return _format_rag_result(result)
    return f"Tool result: {json.dumps(result, ensure_ascii=False)}"


_MAX_PASSAGE_CHARS = 600  # truncate per-passage to keep total prompt manageable


def _format_rag_result(result: dict[str, Any]) -> str:
    """Format ragSearch hits as content-first plain-text passages for the LLM.

    Layout:
        Tool result: Found N passages. Synthesize them to answer the user.

        [1] (source, score=X.XX)
        <content>

        Source: <title> — <url>
        ---
    """
    hits = result.get("hits") or []
    if not hits:
        return "Tool result: No relevant passages found in the knowledge base."

    parts: list[str] = [
        f"Tool result: Found {len(hits)} passage(s). Synthesize them to answer the user."
    ]
    for i, hit in enumerate(hits, start=1):
        source = hit.get("source") or hit.get("source_tag") or "unknown"
        score = float(hit.get("score") or 0.0)
        content = str(hit.get("content") or "").strip()
        if len(content) > _MAX_PASSAGE_CHARS:
            content = content[:_MAX_PASSAGE_CHARS] + "..."
        title = hit.get("title")
        url = hit.get("url")
        attribution_bits = [b for b in (title, url) if b]
        attribution = f"Source: {' — '.join(attribution_bits)}" if attribution_bits else ""
        parts.append(
            f"\n[{i}] ({source}, score={score:.2f})\n{content}"
            + (f"\n{attribution}" if attribution else "")
            + "\n---"
        )
    return "\n".join(parts)


async def run_agent(
    user_message: str, textstore: TextStore, vectorstore: VectorStore, max_steps: int = 5
) -> str:
    """
    Main agent loop:
    - Calls the model (Ollama /api/chat)
    - Detects tool-call blocks
    - Executes tools and feeds results back into the conversation
    - Stops when the model answers normally
    """
    system_prompt = get_system_prompt()  # picks english|symbolic via OLLAMA_CHAT_PROMPT_STYLE

    messages: list[OllamaChatMessage] = [  # conversation state sent to Ollama each turn
        {"role": "system", "content": system_prompt},  # system instructions
        {"role": "user", "content": str(user_message or "")},  # user's message content
    ]

    # Prevent repeating the exact same tool call forever.
    seen_calls: set[str] = set()  # used to detect repeated tool calls
    last_text = ""  # keep last assistant text in case we exit by max_steps

    for _ in range(int(max_steps)):  # limit the number of tool-loop iterations
        assistant_text = await chat(messages)  # call Ollama (non-stream) to get assistant output
        last_text = assistant_text  # save last output for fallback return
        if _debug_enabled():  # optional debug logging
            print("[python-ai] model reply:", assistant_text)  # print raw model text

        # If there's no tool block, we treat it as the final answer.
        parsed = _parse_tool_block(assistant_text)  # attempt to parse TOOL/INPUT block
        if not parsed:  # no tool request -> normal answer
            return assistant_text  # return as final reply

        tool, payload = parsed  # unpack tool name and its JSON payload
        call_key = f"{tool}:{json.dumps(payload, sort_keys=True, ensure_ascii=False)}"  # stable tool-call key
        if call_key in seen_calls:  # repeated same call means we're stuck in a loop
            return "Sorry, I couldn't complete the task."  # abort gracefully
        seen_calls.add(call_key)  # remember this call

        tool_result: Any  # will hold the tool's output
        try:
            if tool == "getCurrentTime":
                tool_result = {"time": datetime.now(timezone.utc).isoformat()}  # return current UTC time as ISO string
            elif tool == "calculator":
                expr = str(payload.get("expression", ""))  # read expression field from payload
                tool_result = _calculator(expr)  # run safe calculator
                if isinstance(tool_result, dict) and tool_result.get("ok") is False:  # calculator returned ok=false
                    raise ValueError(tool_result.get("error") or "Calculator error")  # convert to exception for retry
            elif tool == "ragSearch":
                q = str(payload.get("query", "")).strip()  # read query string
                if not q:  # query is required
                    raise ValueError('Invalid input for ragSearch. Expected: {"query": "your search terms"}')  # validation error
                top_k = int(payload.get("topK", 3) or 3)
                tool_result = await rag_search(q, textstore, vectorstore, top_k=top_k)
            else:
                raise ValueError(f"Invalid tool: {tool}")  # model requested an unsupported tool
        except Exception as e:
            # Feed tool error back to the model to self-correct (same strategy as TS).
            messages.append({"role": "assistant", "content": assistant_text})  # store assistant attempt in history
            messages.append(  # append a new user message describing the tool error
                {
                    "role": "user",
                    "content": f"Tool error: {str(e)}\nUse only these tools: calculator, getCurrentTime, ragSearch\nPlease correct your tool usage (or answer normally without calling a tool).",
                }
            )
            continue  # go to next step and ask model again

        # Provide the tool result back to the model as the next user message.
        messages.append({"role": "assistant", "content": assistant_text})  # store assistant tool-call message
        messages.append(  # feed tool output back as a user message
            {"role": "user", "content": _format_tool_result_for_model(tool, payload, tool_result)}
        )

    return last_text or "Sorry, I couldn't complete the task."  # fallback if max_steps reached


class StreamEvent(TypedDict, total=False):
    """
    SSE event payload (data field).

    The SSE event name is carried separately (token/thought/tool_call/tool_result/final/error).
    """

    text: str
    tool: str
    input: dict[str, Any]
    output: Any
    reply: str
    message: str


StreamEventName = Literal["token", "thought", "tool_call", "tool_result", "final", "error"]


async def run_agent_stream(
    user_message: str, textstore: TextStore, vectorstore: VectorStore, max_steps: int = 5
) -> AsyncIterator[tuple[StreamEventName, StreamEvent]]:
    """
    Streaming version of `run_agent`.

    Yields (event_name, payload) tuples suitable for SSE.
    This does NOT expose real chain-of-thought; it streams progress + output.
    """

    system_prompt = get_system_prompt()  # same switcher as run_agent above

    messages: list[OllamaChatMessage] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": str(user_message or "")},
    ]

    seen_calls: set[str] = set()
    last_text = ""

    yield ("thought", {"text": "Starting agent..."})

    for step in range(1, int(max_steps) + 1):
        yield ("thought", {"text": f"Calling model (step {step}/{max_steps})..."})

        # Stream model output and also capture the full message for tool parsing.
        assistant_text_parts: list[str] = []
        try:
            async for delta in chat_stream(messages):
                assistant_text_parts.append(delta)
                last_text += delta
                yield ("token", {"text": delta})
        except Exception as e:
            yield ("error", {"message": f"Upstream model error: {str(e)}"})
            return

        assistant_text = "".join(assistant_text_parts).strip()
        if _debug_enabled():
            print("[python-ai] streamed assistant_text:", assistant_text)

        parsed = _parse_tool_block(assistant_text)
        if not parsed:
            # Normal completion
            yield ("final", {"reply": assistant_text})
            return

        tool, payload = parsed
        yield ("tool_call", {"tool": tool, "input": payload})

        call_key = f"{tool}:{json.dumps(payload, sort_keys=True, ensure_ascii=False)}"
        if call_key in seen_calls:
            yield ("error", {"message": "Repeat tool call detected; aborting."})
            return
        seen_calls.add(call_key)

        tool_result: Any
        try:
            if tool == "getCurrentTime":
                tool_result = {"time": datetime.now(timezone.utc).isoformat()}
            elif tool == "calculator":
                expr = str(payload.get("expression", ""))
                tool_result = _calculator(expr)
                if isinstance(tool_result, dict) and tool_result.get("ok") is False:
                    raise ValueError(tool_result.get("error") or "Calculator error")
            elif tool == "ragSearch":
                q = str(payload.get("query", "")).strip()
                if not q:
                    raise ValueError('Invalid input for ragSearch. Expected: {"query": "your search terms"}')
                top_k = int(payload.get("topK", 3) or 3)
                tool_result = await rag_search(q, textstore, vectorstore, top_k=top_k)
            else:
                raise ValueError(f"Invalid tool: {tool}")
        except Exception as e:
            yield ("tool_result", {"tool": tool, "output": {"ok": False, "error": str(e)}})
            messages.append({"role": "assistant", "content": assistant_text})
            messages.append(
                {
                    "role": "user",
                    "content": f"Tool error: {str(e)}\nUse only these tools: calculator, getCurrentTime, ragSearch\nPlease correct your tool usage (or answer normally without calling a tool).",
                }
            )
            continue

        yield ("tool_result", {"tool": tool, "output": tool_result})
        messages.append({"role": "assistant", "content": assistant_text})
        messages.append({"role": "user", "content": _format_tool_result_for_model(tool, payload, tool_result)})

    yield ("final", {"reply": last_text or "Sorry, I couldn't complete the task."})
