"""API client tests: a fake requests.request stands in for the mock server, so these run offline."""

import json

import pytest
import requests

from api import client


def fake_response(status, body=None, text=""):
    response = requests.Response()
    response.status_code = status
    response._content = (json.dumps(body) if body is not None else text).encode()
    return response


@pytest.fixture
def serve(monkeypatch):
    """Make client.request get `outcome` (a response, or an exception to raise) instead of calling the network."""
    def install(outcome):
        def fake_request(*args, **kwargs):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        monkeypatch.setattr(client.requests, "request", fake_request)
    return install


def test_success_merges_response_body(serve):
    serve(fake_response(200, {"matches": []}))

    assert client.request("GET", "/patients/search") == {"success": True, "matches": []}


def test_error_uses_api_code_and_message(serve):
    serve(fake_response(409, {"code": "slot_taken", "message": "Slot is no longer available"}))

    assert client.request("POST", "/appointments", body={}) == {
        "success": False, "status": 409, "error_code": "slot_taken", "error": "Slot is no longer available",
    }


def test_error_without_json_body(serve):
    serve(fake_response(503, text="down"))

    result = client.request("GET", "/providers")

    assert result["success"] is False and result["status"] == 503 and result["error_code"] == "unknown"


def test_unreachable_server_does_not_raise(serve):
    serve(requests.ConnectionError("refused"))

    result = client.request("GET", "/providers")

    assert result["success"] is False and result["error_code"] == "unreachable"
