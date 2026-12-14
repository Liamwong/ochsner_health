"""Thin client for the mock scheduling API. Never raises: failures come back as {"success": False, ...}."""

from typing import Any, Dict, Optional

import requests

BASE_URL = "http://127.0.0.1:4010"  # not "localhost": it can resolve to IPv6 first, and the mock only listens on IPv4
TIMEOUT_SECONDS = 10


def request(method: str, path: str, params: Optional[dict] = None, body: Optional[dict] = None) -> Dict[str, Any]:
    """Call the API. Success: {"success": True, **response_json}.
    Failure: {"success": False, "status", "error_code", "error"}, using the API's own code and message."""
    try:
        response = requests.request(method, BASE_URL + path, params=params, json=body, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as e:
        return {"success": False, "status": None, "error_code": "unreachable",
                "error": f"Scheduling API unreachable ({e.__class__.__name__})"}

    try:
        data = response.json()
    except ValueError:
        data = {}

    if not response.ok:
        return {"success": False, "status": response.status_code,
                "error_code": data.get("code", "unknown"), "error": data.get("message", response.reason)}
    return {"success": True, **data}
