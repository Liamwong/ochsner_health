from agent import tools
from agent.session import Session


def test_every_tool_schema_has_a_function():
    """Guards against adding a schema to TOOLS without registering it in FUNCTIONS, or the reverse."""
    assert {tool["function"]["name"] for tool in tools.TOOLS} == set(tools.FUNCTIONS)


def test_execute_function_unknown_name():
    assert tools.execute_function("rm_rf", {}, Session()) == {"success": False, "error": "Unknown function: rm_rf"}


def test_execute_function_wrong_arguments(ping_tool):
    result = tools.execute_function("ping", {"extra": 1}, Session())

    assert result["success"] is False
    assert result["error"].startswith("Invalid arguments for ping")


def test_execute_function_catches_tool_exceptions(monkeypatch, ping_tool):
    def broken(session, **_):
        raise ValueError("boom")

    monkeypatch.setitem(tools.FUNCTIONS, "ping", broken)

    assert tools.execute_function("ping", {}, Session()) == {"success": False, "error": "ping failed: boom"}

