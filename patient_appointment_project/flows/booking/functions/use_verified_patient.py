from typing import Any, Dict

from agent.session import Session
from services.tool_schema import function_schema


def use_verified_patient(session: Session) -> Dict[str, Any]:
    """Skip identification when the patient was already verified earlier in this conversation."""
    if not session.patient_id:
        return {"success": False, "error": "No patient has been verified yet. Ask for phone number and date of birth."}
    return {"success": True, "outcome": "one_match", "first_name": session.patient_first_name}


SCHEMA = function_schema(
    "use_verified_patient", "Continue with the patient already verified earlier in this conversation.", {},
)
