import json
from datetime import date

import pytest

from agent import loop
from agent.session import Session
from conftest import FakeClient, response, tool_call


def new_messages():
    return [{"role": "system", "content": loop.build_system_prompt(date(2026, 1, 5), Session())}]


def test_system_prompt_includes_weekday_and_date():
    assert "Monday, 2026-01-05" in loop.build_system_prompt(date(2026, 1, 5), Session())


def test_plain_reply_without_tools():
    client = FakeClient([response("Hi there")])
    messages = new_messages()

    result = loop.get_agent_reply(client, "m", messages, Session())

    assert result.reply == "Hi there"
    assert result.error is None
    assert messages[-1] == {"role": "assistant", "content": "Hi there"}
    assert result.usage == {"input_tokens": 10, "output_tokens": 5, "model_calls": 1}


def test_runs_tool_then_replies(ping_tool):
    client = FakeClient([
        response(tool_calls=[tool_call("ping", {})]),
        response("Pong."),
    ])
    messages = new_messages()

    result = loop.get_agent_reply(client, "m", messages, Session())

    assert result.reply == "Pong."
    assert [call["name"] for call in result.tool_calls] == ["ping"]
    tool_message = messages[2]
    assert tool_message["role"] == "tool" and tool_message["tool_call_id"] == "call_1"
    assert json.loads(tool_message["content"])["success"] is True
    # the second request carries the tool result back to the model
    assert client.requests[1]["messages"][-1]["role"] == "tool"


def test_tool_error_goes_back_to_model():
    client = FakeClient([
        response(tool_calls=[tool_call("nope", {})]),
        response("Sorry, that tool doesn't exist."),
    ])
    messages = new_messages()

    loop.get_agent_reply(client, "m", messages, Session())

    assert json.loads(messages[2]["content"]) == {"success": False, "error": "Unknown function: nope"}


def test_invalid_json_arguments():
    record = loop.handle_tool_call(tool_call("ping", "{expr"), Session())

    assert record["arguments"] == "{expr"
    assert record["result"] == {"success": False, "error": "Tool arguments were not valid JSON"}


def test_stops_after_max_tool_rounds(monkeypatch, ping_tool):
    monkeypatch.setattr(loop, "MAX_TOOL_ROUNDS", 2)
    repeat = response(tool_calls=[tool_call("ping", {})])
    client = FakeClient([repeat, repeat])

    result = loop.get_agent_reply(client, "m", new_messages(), Session())

    assert result.error.startswith("Stopped after 2 tool rounds")
    assert result.usage["model_calls"] == 2


def test_api_errors_propagate():
    client = FakeClient([RuntimeError("down")])

    with pytest.raises(RuntimeError):
        loop.get_agent_reply(client, "m", new_messages(), Session())
