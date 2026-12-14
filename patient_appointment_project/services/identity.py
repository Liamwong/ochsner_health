"""Patient identity helpers shared by flow functions. Code holds the record; the model only ever gets the first name."""

from typing import Any, Dict

from agent.session import Session
from services.handoff import handoff

IDENTITY_UTTERANCE = (
    "I'm sorry, I wasn't able to confirm your identity, so I can't access your records. "
    "I've passed this to our staff, who will follow up with you."
)


def verify_patient(session: Session, record: Dict[str, Any]) -> Dict[str, Any]:
    """Store the verified patient on the session. Returns the only detail the model may see."""
    session.patient_id = record["patientId"]
    session.patient_first_name = record["firstName"]
    session.identity_misses = 0
    return {"success": True, "outcome": "one_match", "first_name": record["firstName"]}


def identity_handoff(session: Session, summary: str) -> Dict[str, Any]:
    """Hand off with reason identity_unclear. The summary must not contain phone, DOB or other identifiers."""
    result = handoff(session, "identity_unclear", summary, IDENTITY_UTTERANCE)
    if result["success"]:
        return {"success": False, "error_code": "identity_unclear", "error": "Identity not confirmed; handed off."}
    return result
