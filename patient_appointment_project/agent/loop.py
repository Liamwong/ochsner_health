"""Agent loop: call the model, run its tool calls, repeat until it replies with text."""

import json
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

from openai import OpenAI

from agent import flows, tools
from agent.session import Session

MAX_TOOL_ROUNDS = 8  # max consecutive tool-call rounds per user turn


def verified_line(session: Session) -> str:
    """The only patient detail the model gets: whether someone is verified, and their first name."""
    if session.patient_id:
        return f"Patient verified earlier in this conversation: {session.patient_first_name}."
    return "No patient has been verified in this conversation."


def build_system_prompt(today: date, session: Session) -> str:
    """Base rules plus either the flow catalog (outside a flow) or the current step's prompt (inside one).
    Rebuilt every tool round, because a tool call can start, advance or leave a flow."""
    base = f"""You are a scheduling assistant for a medical clinic, running in a terminal.

# Context
Today is {today.strftime('%A')}, {today.isoformat()}.
{verified_line(session)}

# Rules
- Never give medical advice, triage symptoms or suggest whether to wait. Hand off with reason medical_advice.
- If the user asks for a human, hand off with reason user_requested.
- Only state facts that came from a tool result. Never invent providers, slots, patients or confirmations.
- If a tool returns an error, explain it plainly and specifically. Never claim something succeeded when it failed.
- Never tell the user they are being passed to staff unless you call handoff in that same turn.
- Keep replies short. Output is shown in a plain terminal: no markdown headers, tables or bold text; simple lists are fine."""
    if session.flow:
        return f"{base}\n\n{flows.step_prompt(tools.FLOWS, session)}"
    if tools.FLOWS:
        return f"{base}\n\n{flows.catalog_prompt(tools.FLOWS)}"
    return base


@dataclass
class Result:
    """One agent turn: the reply (or error), every tool call made, and timing/token counts."""

    reply: str = ""
    error: Optional[str] = None
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    timings: Dict[str, float] = field(default_factory=lambda: {"model": 0.0, "tools": 0.0})
    usage: Dict[str, int] = field(default_factory=dict)
    position: str = "general"  # flow/step at the end of the turn


def handle_tool_call(tool_call, session: Session) -> Dict[str, Any]:
    """Run one tool call. Returns {"name", "arguments", "result"}, plus "transition" {"from", "to", "reason"} when
    the call moved the session to another flow step. Goes into Result.tool_calls; the model only sees "result"."""
    name = tool_call.function.name
    try:
        arguments = json.loads(tool_call.function.arguments or "{}")
    except json.JSONDecodeError:
        return {
            "name": name,
            "arguments": tool_call.function.arguments,
            "result": {"success": False, "error": "Tool arguments were not valid JSON"},
        }
    before = flows.position(session)
    record = {"name": name, "arguments": arguments, "result": tools.execute_function(name, arguments, session)}
    after = flows.position(session)
    if after != before:
        record["transition"] = {"from": before, "to": after,
                                "reason": flows.transition_reason(name, arguments, record["result"])}
    return record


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


def get_agent_reply(client: OpenAI, model: str, messages: list, session: Session) -> Result:
    """Call the model, running its tool calls until it replies with text.

    The system prompt (messages[0]) and the tool list are rebuilt before every model call. Mutates `messages` with the assistant and tool turns. API errors (openai.OpenAIError) are raised
    for the caller to handle.
    """
    start = time.perf_counter()
    result = Result()
    session.user_turn += 1  # one call per user message; await_user steps compare against this

    for _ in range(MAX_TOOL_ROUNDS):
        messages[0]["content"] = build_system_prompt(date.today(), session)
        model_start = time.perf_counter()
        response = client.chat.completions.create(model=model, messages=messages, tools=tools.tools_for(session))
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
            record = handle_tool_call(tool_call, session)
            result.timings["tools"] += time.perf_counter() - tool_start
            result.tool_calls.append(record)
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": json.dumps(record["result"], default=str),
            })

        if session.ended:
            # A handoff (by the model or by code inside a tool) ends the turn: its utterance is the final reply.
            result.reply = session.handoff_utterance
            messages.append({"role": "assistant", "content": result.reply})
            break
    else:
        result.error = f"Stopped after {MAX_TOOL_ROUNDS} tool rounds without a final answer. Try rephrasing."

    result.position = flows.position(session)
    result.timings["total"] = time.perf_counter() - start
    return result
