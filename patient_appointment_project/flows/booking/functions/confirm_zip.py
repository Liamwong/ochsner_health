from typing import Any, Dict

from agent.session import Session
from services.identity import identity_handoff, verify_patient
from services.tool_schema import function_schema


def confirm_zip(session: Session, zip_code: str) -> Dict[str, Any]:
    """Pick between several matching records by zip code. No unique match hands off (identity_unclear)."""
    matches = [p for p in session.flow_data.get("candidates", []) if p["zipCode"] == zip_code.strip()]
    if len(matches) == 1:
        session.flow_data.pop("candidates")
        return verify_patient(session, matches[0])
    return identity_handoff(session, "Several patient records matched and the zip code did not identify one.")


SCHEMA = function_schema(
    "confirm_zip", "Identify the patient by zip code when several records matched.",
    {"zip_code": {"type": "string"}}, required=("zip_code",),
)
