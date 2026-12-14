"""Flow engine tests, using a small fixture flow written to a temp folder (no real flows or API needed)."""

from datetime import date

import pytest

from agent import flows, loop, tools
from agent.session import Session
from conftest import FakeClient, response, tool_call

FLOW_MD = """---
entry: ask
description: Look things up.
---
"""

ASK = """---
summary: Ask what to look up.
functions: [lookup]
transitions:
  found: show
  done: exit
---
ASK PROMPT BODY
"""

SHOW = """---
summary: Show the results.
---
SHOW PROMPT BODY
"""


LOOKUP_PY = """
def lookup(session, outcome):
    return {"success": True, "outcome": outcome}


SCHEMA = {"type": "function", "function": {
    "name": "lookup", "parameters": {"type": "object", "properties": {"outcome": {"type": "string"}}}}}
"""


def write_flow(root, name="demo", flow_md=FLOW_MD, lookup_py=LOOKUP_PY, **steps):
    """Write flows/<name>/flow.md, steps/<step>.md for each step, and functions/lookup.py. Returns root."""
    (root / name / "steps").mkdir(parents=True)
    (root / name / "flow.md").write_text(flow_md)
    for step, text in steps.items():
        (root / name / "steps" / f"{step}.md").write_text(text)
    if lookup_py is not None:
        (root / name / "functions").mkdir()
        (root / name / "functions" / "lookup.py").write_text(lookup_py)
    return root


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """Install the demo flow (with its `lookup` function) in place of the real flows."""
    loaded = flows.load_flows(write_flow(tmp_path, ask=ASK, show=SHOW))
    monkeypatch.setattr(tools, "FLOWS", loaded)
    return loaded


def names(tool_list):
    return {tool["function"]["name"] for tool in tool_list}


# --- loading and validation -------------------------------------------------


def test_loads_flow_with_entry_description_and_steps(demo):
    flow = demo["demo"]
    assert (flow.entry, flow.description) == ("ask", "Look things up.")
    assert [step.name for step in flow.outline()] == ["ask", "show"]
    assert flow.steps["ask"].prompt == "ASK PROMPT BODY"


@pytest.mark.parametrize("steps, message", [
    ({"show": SHOW}, "entry 'ask' is not a step"),
    ({"ask": ASK.replace("[lookup]", "[nope]"), "show": SHOW}, "function nope has no file functions/nope.py"),
    ({"ask": ASK.replace("found: show", "found: missing"), "show": SHOW}, "unknown step missing"),
    ({"ask": ASK, "show": "no frontmatter"}, "missing YAML frontmatter"),
])
def test_broken_flows_fail_at_load(tmp_path, steps, message):
    with pytest.raises(ValueError, match=message):
        flows.load_flows(write_flow(tmp_path, **steps))


@pytest.mark.parametrize("lookup_py, message", [
    (LOOKUP_PY.replace("SCHEMA = ", "NOT_SCHEMA = "), "needs a function lookup and a SCHEMA"),
    (LOOKUP_PY.replace("def lookup(", "def look_up("), "needs a function lookup and a SCHEMA"),
    (LOOKUP_PY.replace('"name": "lookup"', '"name": "other"'), "SCHEMA is named other"),
])
def test_broken_function_file_fails_at_load(tmp_path, lookup_py, message):
    with pytest.raises(ValueError, match=message):
        flows.load_flows(write_flow(tmp_path, lookup_py=lookup_py, ask=ASK, show=SHOW))


def test_step_cannot_use_another_flows_function(tmp_path):
    write_flow(tmp_path, name="other", ask=ASK, show=SHOW)
    with pytest.raises(ValueError, match="function lookup has no file"):
        flows.load_flows(write_flow(tmp_path, name="plain", lookup_py=None, ask=ASK, show=SHOW))


def test_flow_md_needs_a_description(tmp_path):
    with pytest.raises(ValueError, match="needs a description"):
        flows.load_flows(write_flow(tmp_path, flow_md="---\nentry: ask\n---\n", ask=ASK, show=SHOW))


def test_folders_without_flow_md_are_not_flows(tmp_path):
    (tmp_path / "notes" / "steps").mkdir(parents=True)
    assert flows.load_flows(tmp_path) == {}
    assert flows.load_flows(tmp_path / "absent") == {}


# --- prompts and tool scoping -----------------------------------------------


def test_outside_a_flow_model_sees_catalog_not_step_prompts(demo):
    prompt = loop.build_system_prompt(date(2026, 1, 5), Session())

    assert "- demo: Look things up." in prompt and "1. Ask what to look up." in prompt and "2. Show the results." in prompt
    assert "ASK PROMPT BODY" not in prompt
    assert names(tools.tools_for(Session())) == {"handoff", "start_flow"}


def test_inside_a_flow_model_sees_only_the_step(demo):
    session = Session()
    tools.execute_function("start_flow", {"name": "demo"}, session)

    prompt = loop.build_system_prompt(date(2026, 1, 5), session)
    assert "ASK PROMPT BODY" in prompt and "Look things up." not in prompt
    assert names(tools.tools_for(session)) == {"handoff", "exit_flow", "lookup"}


def test_step_function_cannot_run_outside_its_step(demo):
    result = tools.execute_function("lookup", {"outcome": "found"}, Session())

    assert result == {"success": False, "error": "lookup is not available at this point in the conversation"}


def test_unknown_flow_is_rejected(demo):
    session = Session()

    assert tools.execute_function("start_flow", {"name": "nope"}, session)["success"] is False
    assert session.flow is None


# --- transitions --------------------------------------------------------------


def test_outcome_moves_to_next_step(demo):
    session = Session()
    tools.execute_function("start_flow", {"name": "demo"}, session)

    tools.execute_function("lookup", {"outcome": "found"}, session)

    assert (session.flow, session.step) == ("demo", "show")


def test_unmapped_outcome_stays_on_step(demo):
    session = Session()
    tools.execute_function("start_flow", {"name": "demo"}, session)

    tools.execute_function("lookup", {"outcome": "something_else"}, session)

    assert session.step == "ask"


def test_exit_outcome_completes_the_flow(demo):
    session = Session()
    tools.execute_function("start_flow", {"name": "demo"}, session)

    tools.execute_function("lookup", {"outcome": "done"}, session)

    assert session.flow is None and session.step is None


def test_exit_flow_keeps_patient_and_drops_flow_data(demo):
    session = Session(patient_id="pat_1001")
    tools.execute_function("start_flow", {"name": "demo"}, session)
    session.flow_data["slots"] = ["slot_1"]

    result = tools.execute_function("exit_flow", {"reason": "user wants something else"}, session)

    assert result["success"] is True and result["left_flow"] == "demo"
    assert (session.flow, session.flow_data, session.patient_id) == (None, {}, "pat_1001")


# --- the loop rebuilds prompt and tools after every tool round ----------------


def test_start_then_step_function_in_one_turn(demo):
    client = FakeClient([
        response(tool_calls=[tool_call("start_flow", {"name": "demo"})]),
        response(tool_calls=[tool_call("lookup", {"outcome": "found"}, call_id="call_2")]),
        response("Here are your results."),
    ])
    session = Session()
    messages = [{"role": "system", "content": ""}]

    result = loop.get_agent_reply(client, "m", messages, session)

    assert result.reply == "Here are your results."
    assert [names(request["tools"]) for request in client.requests] == [
        {"handoff", "start_flow"},
        {"handoff", "exit_flow", "lookup"},
        {"handoff", "exit_flow"},
    ]
    assert "SHOW PROMPT BODY" in client.requests[2]["messages"][0]["content"]
    assert session.step == "show"


def test_exit_then_general_tools_in_same_turn(demo):
    client = FakeClient([
        response(tool_calls=[tool_call("exit_flow", {"reason": "off topic"})]),
        response("Sure, what else can I help with?"),
    ])
    session = Session()
    tools.execute_function("start_flow", {"name": "demo"}, session)

    loop.get_agent_reply(client, "m", [{"role": "system", "content": ""}], session)

    assert names(client.requests[1]["tools"]) == {"handoff", "start_flow"}
    assert "- demo: Look things up." in client.requests[1]["messages"][0]["content"]


def test_transitions_are_recorded_with_reason(demo):
    client = FakeClient([
        response(tool_calls=[tool_call("start_flow", {"name": "demo"})]),
        response(tool_calls=[tool_call("lookup", {"outcome": "something_else"}, call_id="call_2")]),
        response(tool_calls=[tool_call("lookup", {"outcome": "found"}, call_id="call_3")]),
        response(tool_calls=[tool_call("exit_flow", {"reason": "user changed topic"}, call_id="call_4")]),
        response("Done."),
    ])

    result = loop.get_agent_reply(client, "m", [{"role": "system", "content": ""}], Session())

    assert [call.get("transition") for call in result.tool_calls] == [
        {"from": "general", "to": "demo/ask", "reason": "start_flow"},
        None,  # outcome with no transition: stays on the step
        {"from": "demo/ask", "to": "demo/show", "reason": "outcome found"},
        {"from": "demo/show", "to": "general", "reason": "exit_flow: user changed topic"},
    ]
    assert result.position == "general"
    assert "transition" not in str(client.requests[-1]["messages"])  # debug info never reaches the model


def test_await_user_step_hides_functions_until_next_user_message(tmp_path, monkeypatch):
    waiting = SHOW.replace("summary: Show the results.", "summary: Show the results.\nfunctions: [lookup]\nawait_user: true")
    loaded = flows.load_flows(write_flow(tmp_path, ask=ASK, show=waiting))
    monkeypatch.setattr(tools, "FLOWS", loaded)
    session = Session()
    tools.execute_function("start_flow", {"name": "demo"}, session)

    tools.execute_function("lookup", {"outcome": "found"}, session)  # enters `show` this turn
    assert names(tools.tools_for(session)) == {"handoff", "exit_flow"}

    session.user_turn += 1  # the user replies
    assert names(tools.tools_for(session)) == {"handoff", "exit_flow", "lookup"}
