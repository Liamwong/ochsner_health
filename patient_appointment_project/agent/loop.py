"""Agent loop: call the model, run its tool calls, repeat until it replies with text."""

import json
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

from openai import OpenAI

from agent.tools import TOOLS, execute_function

MAX_TOOL_ROUNDS = 8  # max consecutive tool-call rounds per user turn


def build_system_prompt(today: date) -> str:
    """Edit this to give the agent its job. Rebuilt each turn so the date stays correct past midnight."""
    return f"""You are a helpful general-purpose assistant running in a terminal.

# Context
Today is {today.strftime('%A')}, {today.isoformat()}.

# Rules
- Use a tool whenever it gives a more reliable answer than guessing.
- If a tool returns an error, read it, then fix the call or explain the problem plainly.
- Keep replies short. Output is shown in a plain terminal: no markdown headers, tables or bold text; simple lists are fine."""


@dataclass
class Result:
    """One agent turn: the reply (or error), every tool call made, and timing/token counts."""

    reply: str = ""
    error: Optional[str] = None
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    timings: Dict[str, float] = field(default_factory=lambda: {"model": 0.0, "tools": 0.0})
    usage: Dict[str, int] = field(default_factory=dict)


def handle_tool_call(tool_call) -> Dict[str, Any]:
    """Run one tool call. Returns {"name", "arguments", "result"}, which goes into Result.tool_calls."""
    name = tool_call.function.name
    try:
        arguments = json.loads(tool_call.function.arguments or "{}")
    except json.JSONDecodeError:
        return {
            "name": name,
            "arguments": tool_call.function.arguments,
            "result": {"success": False, "error": "Tool arguments were not valid JSON"},
        }
    return {"name": name, "arguments": arguments, "result": execute_function(name, arguments)}


def add_usage(result: Result, usage) -> None:
    """Accumulate token counts across model calls, for cost checks."""
    if usage is None:
        return
    for key, value in (
        ("input_tokens", usage.prompt_tokens),
        ("output_tokens", usage.completion_tokens),
        ("model_calls", 1),
    ):
        result.usage[key] = result.usage.get(key, 0) + (value or 0)


def get_agent_reply(client: OpenAI, model: str, messages: list) -> Result:
    """Call the model, running its tool calls until it replies with text.

    Mutates `messages` with the assistant and tool turns. API errors (openai.OpenAIError) are raised
    for the caller to handle.
    """
    start = time.perf_counter()
    result = Result()

    for _ in range(MAX_TOOL_ROUNDS):
        model_start = time.perf_counter()
        response = client.chat.completions.create(model=model, messages=messages, tools=TOOLS)
        result.timings["model"] += time.perf_counter() - model_start
        add_usage(result, response.usage)
        message = response.choices[0].message

        entry = {"role": "assistant", "content": message.content}
        if message.tool_calls:
            entry["tool_calls"] = [tool_call.model_dump() for tool_call in message.tool_calls]
        messages.append(entry)

        if not message.tool_calls:
            result.reply = message.content or ""
            break

        for tool_call in message.tool_calls:
            tool_start = time.perf_counter()
            record = handle_tool_call(tool_call)
            result.timings["tools"] += time.perf_counter() - tool_start
            result.tool_calls.append(record)
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": json.dumps(record["result"], default=str),
            })
    else:
        result.error = f"Stopped after {MAX_TOOL_ROUNDS} tool rounds without a final answer. Try rephrasing."

    result.timings["total"] = time.perf_counter() - start
    return result
