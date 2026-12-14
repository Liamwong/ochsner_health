"""Human handoff. Code calls this directly with hardcoded arguments; the `handoff` tool calls it with the model's."""

from pathlib import Path
from typing import Any, Dict

import yaml

from agent.session import Session
from api import client

# name -> when to use it. Maintained in handoff_reasons.yaml; the model picks from these.
HANDOFF_REASONS: Dict[str, str] = {
    entry["name"]: entry["description"]
    for entry in yaml.safe_load((Path(__file__).parent / "handoff_reasons.yaml").read_text())
}


def handoff(session: Session, reason: str, summary: str, utterance: str) -> Dict[str, Any]:
    """Queue the conversation for a human. `utterance` is what the assistant says to the user as it hands off.

    On success the session stores the handoff ID and utterance, which ends the conversation. Never raises.
    """
    if reason not in HANDOFF_REASONS:
        return {"success": False, "error": f"reason must be one of: {', '.join(HANDOFF_REASONS)}"}
    body = {"reason": reason, "summary": summary}
    if session.patient_id:
        body["patientId"] = session.patient_id
    result = client.request("POST", "/handoffs", body=body)
    if not result["success"]:
        return {"success": False, "error_code": result["error_code"],
                "error": f"The handoff could not be created ({result['error']}). Nobody has been notified."}
    session.handoff_id = result["handoffId"]
    session.handoff_utterance = utterance
    return {"success": True, "handoffId": result["handoffId"], "status": result["status"]}
