from typing import Any, Dict

from agent.session import Session
from services.identity import identity_handoff, verify_patient
from services.scheduling import call_api, normalize_phone
from services.tool_schema import function_schema


def search_patient(session: Session, phone: str, date_of_birth: str) -> Dict[str, Any]:
    """GET /patients/search. Outcomes: one_match, multiple_matches, no_match (the second miss hands off).
    Matching records stay in code (flow_data["candidates"]); the model gets at most a first name or a count."""
    result = call_api(session, "GET", "/patients/search", params={"phone": normalize_phone(phone), "dob": date_of_birth})
    if not result["success"]:
        return result
    matches = result["matches"]
    if len(matches) == 1:
        return verify_patient(session, matches[0])
    if len(matches) > 1:
        session.flow_data["candidates"] = matches
        return {"success": True, "outcome": "multiple_matches", "match_count": len(matches)}
    session.identity_misses += 1
    if session.identity_misses >= 2:
        return identity_handoff(session, "No patient record matched the phone and date of birth after two attempts.")
    return {"success": True, "outcome": "no_match",
            "note": "No record found. Ask the user to re-check their phone number and date of birth once."}


SCHEMA = function_schema(
    "search_patient", "Look up the patient by phone number and date of birth.",
    {"phone": {"type": "string", "description": "As the user gave it, e.g. 555-0101."},
     "date_of_birth": {"type": "string", "description": "YYYY-MM-DD."}},
    required=("phone", "date_of_birth"),
)
