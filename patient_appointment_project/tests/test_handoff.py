"""Handoff tests: the API client is faked, so these run offline."""

from datetime import date

from pathlib import Path

import pytest
import yaml

from agent import loop
from agent.session import Session
from agent.tools import TOOLS, execute_function
from conftest import FakeClient, response, tool_call
from services import handoff as handoff_module
from services.handoff import handoff

UTTERANCE = "I can't give medical advice, so I'm connecting you with our staff."


@pytest.fixture
def api(monkeypatch):
    """Fake client.request: records each call and returns `api.result`."""
    class FakeApi:
        result = {"success": True, "handoffId": "ho_1", "status": "queued"}

        def __init__(self):
            self.calls = []

        def request(self, method, path, params=None, body=None):
            self.calls.append({"method": method, "path": path, "body": body})
            return self.result

    fake = FakeApi()
    monkeypatch.setattr(handoff_module.client, "request", fake.request)
    return fake


def test_success_ends_session_and_keeps_utterance(api):
    session = Session()

    result = handoff(session, "medical_advice", "User asked about chest pain.", UTTERANCE)

    assert result == {"success": True, "handoffId": "ho_1", "status": "queued"}
    assert session.ended and session.handoff_id == "ho_1" and session.handoff_utterance == UTTERANCE
    # the utterance is for the user, not the API
    assert api.calls == [{"method": "POST", "path": "/handoffs",
                          "body": {"reason": "medical_advice", "summary": "User asked about chest pain."}}]


def test_code_attaches_patient_id(api):
    handoff(Session(patient_id="pat_1001"), "no_availability", "No dermatology slots.", UTTERANCE)

    assert api.calls[0]["body"]["patientId"] == "pat_1001"


def test_invalid_reason_makes_no_api_call(api):
    session = Session()

    result = handoff(session, "bored", "x", UTTERANCE)

    assert result["success"] is False and "reason must be one of" in result["error"]
    assert api.calls == [] and not session.ended


def test_api_failure_keeps_session_open(api):
    api.result = {"success": False, "status": 503, "error_code": "downstream_unavailable", "error": "down"}
    session = Session()

    result = handoff(session, "api_failure", "Scheduling system down.", UTTERANCE)

    assert result["success"] is False and "Nobody has been notified" in result["error"]
    assert not session.ended and session.handoff_utterance is None


def test_tool_passes_model_arguments_through(api):
    session = Session(patient_id="pat_1001")
    arguments = {"reason": "user_requested", "summary": "Wants a person.", "utterance": "Connecting you now."}

    result = execute_function("handoff", arguments, session)

    assert result["success"] is True and session.handoff_utterance == "Connecting you now."
    assert api.calls[0]["body"] == {"reason": "user_requested", "summary": "Wants a person.", "patientId": "pat_1001"}


def test_loop_replies_with_utterance_without_another_model_call(api):
    arguments = {"reason": "medical_advice", "summary": "Chest pain.", "utterance": UTTERANCE}
    client = FakeClient([response(tool_calls=[tool_call("handoff", arguments)])])  # a second model call would fail
    messages = [{"role": "system", "content": loop.build_system_prompt(date(2026, 1, 5), Session())}]

    result = loop.get_agent_reply(client, "m", messages, Session())

    assert result.reply == UTTERANCE and result.error is None
    assert messages[-1] == {"role": "assistant", "content": UTTERANCE}
    assert len(client.requests) == 1


def test_reasons_yaml_matches_api_enum():
    """Guards against a reason in the YAML that the API would reject with a 400, or an API reason left out."""
    spec = yaml.safe_load((Path(__file__).parent.parent / "openapi" / "scheduling-api.yaml").read_text())
    api_enum = spec["paths"]["/handoffs"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]["reason"]["enum"]
    assert set(handoff_module.HANDOFF_REASONS) == set(api_enum)
    assert all(handoff_module.HANDOFF_REASONS.values())  # every reason has a description


def test_tool_schema_lists_every_reason_with_its_description():
    schema = next(tool for tool in TOOLS if tool["function"]["name"] == "handoff")["function"]
    assert schema["parameters"]["properties"]["reason"]["enum"] == list(handoff_module.HANDOFF_REASONS)
    for name, when in handoff_module.HANDOFF_REASONS.items():
        assert f"- {name}: {when}" in schema["description"]
