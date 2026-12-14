from typing import Any, Dict, Optional

from agent.session import Session
from services.scheduling import LOCATIONS, SPECIALTIES, call_api, describe_slots, provider_names
from services.tool_schema import function_schema


def find_availability(session: Session, specialty: str, location: Optional[str] = None) -> Dict[str, Any]:
    """GET /availability for the verified patient. The returned slots are stored in flow_data["offered"];
    only those can be selected later."""
    params = {"patientId": session.patient_id, "specialty": specialty}
    if location:
        params["location"] = location
    result = call_api(session, "GET", "/availability", params=params)
    if not result["success"]:
        return result
    names = provider_names()
    session.flow_data.update(offered={slot["slotId"]: slot for slot in result["slots"]}, names=names, selected=None)
    if not result["slots"]:
        return {"success": True, "outcome": "none", "slots": []}
    return {"success": True, "outcome": "slots_found", "slots": describe_slots(result["slots"], names)}


SCHEMA = function_schema(
    "find_availability", "Find open appointment slots for the verified patient.",
    {"specialty": {"type": "string", "enum": SPECIALTIES}, "location": {"type": "string", "enum": LOCATIONS}},
    required=("specialty",),
)
