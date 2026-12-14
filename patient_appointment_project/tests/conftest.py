"""A fake OpenAI client that replays scripted model responses, so tests need no API key."""

import json
from types import SimpleNamespace

import pytest

from agent import tools


def tool_call(name, arguments, call_id="call_1"):
    """Stand-in for the SDK's tool call object. `arguments` may be a dict or a raw string."""
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=raw),
        model_dump=lambda: {"id": call_id, "type": "function", "function": {"name": name, "arguments": raw}},
    )


def response(content=None, tool_calls=None):
    """Stand-in for a chat completion response."""
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


class FakeClient:
    """Returns the scripted responses in order and records every request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        if isinstance(self.responses[0], Exception):
            raise self.responses.pop(0)
        return self.responses.pop(0)



@pytest.fixture
def ping_tool(monkeypatch):
    """Registers a trivial general `ping` tool, so the agent loop can be tested independently of the real tools."""
    schema = {"type": "function", "function": {"name": "ping", "parameters": {"type": "object", "properties": {}}}}
    monkeypatch.setattr(tools, "TOOLS", tools.TOOLS + [schema])
    monkeypatch.setitem(tools.FUNCTIONS, "ping", lambda session: {"success": True, "pong": True})
