"""booking flow functions.

Code holds everything sensitive or binding in session state: the patient record (flow_data["candidates"],
session.patient_id), the slots the API offered (flow_data["offered"]) and the chosen slot (flow_data["selected"]).
The model only passes what the user said and gets back what it may show.
"""

from typing import Any, Dict, Optional

from agent.session import Session
from services.identity import identity_handoff, verify_patient
from services.scheduling import (
    LOCATIONS, SPECIALTIES, call_api, describe_slot, describe_slots, format_time, normalize_phone, provider_names,
)


def search_patient(session: Session, phone: str, date_of_birth: str) -> Dict[str, Any]:
    """GET /patients/search. Outcomes: one_match, multiple_matches, no_match (the second miss hands off)."""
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


def use_verified_patient(session: Session) -> Dict[str, Any]:
    """Skip identification when the patient was already verified earlier in this conversation."""
    if not session.patient_id:
        return {"success": False, "error": "No patient has been verified yet. Ask for phone number and date of birth."}
    return {"success": True, "outcome": "one_match", "first_name": session.patient_first_name}


def confirm_zip(session: Session, zip_code: str) -> Dict[str, Any]:
    """Pick between several matching records by zip code. No unique match hands off (identity_unclear)."""
    matches = [p for p in session.flow_data.get("candidates", []) if p["zipCode"] == zip_code.strip()]
    if len(matches) == 1:
        session.flow_data.pop("candidates")
        return verify_patient(session, matches[0])
    return identity_handoff(session, "Several patient records matched and the zip code did not identify one.")


def find_availability(session: Session, specialty: str, location: Optional[str] = None) -> Dict[str, Any]:
    """GET /availability for the verified patient. Only the returned slots can be selected later."""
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


def select_slot(session: Session, slot_id: str) -> Dict[str, Any]:
    """Hold one of the offered slots for confirmation. Anything else is refused."""
    offered = session.flow_data.get("offered", {})
    if slot_id not in offered:
        return {"success": False, "error": f"{slot_id} is not one of the slots offered. Use a slot_id from the list."}
    session.flow_data["selected"] = slot_id
    return {"success": True, "outcome": "selected", "slot": describe_slot(offered[slot_id], session.flow_data["names"])}


def choose_another_slot(session: Session) -> Dict[str, Any]:
    """Go back to the slot list without booking."""
    session.flow_data["selected"] = None
    return {"success": True, "outcome": "change", "slots": remaining_slots(session)}


def book_appointment(session: Session) -> Dict[str, Any]:
    """POST /appointments for the held slot, with confirmed: true. Only offered in the confirm step.
    Outcomes: booked (completes the flow) or slot_taken (back to the slot list, minus that slot)."""
    slot_id = session.flow_data.get("selected")
    if not slot_id:
        return {"success": False, "error": "No slot is selected."}
    body = {"patientId": session.patient_id, "slotId": slot_id, "confirmed": True}
    result = call_api(session, "POST", "/appointments", body=body)
    if result["success"]:
        appointment = result["appointment"]
        return {"success": True, "outcome": "booked", "appointment": {
            "appointment_id": appointment["appointmentId"],
            "provider": session.flow_data["names"].get(appointment["providerId"], appointment["providerId"]),
            "specialty": appointment["specialty"],
            "location": appointment["location"],
            "time": format_time(appointment["startTime"]),
            "status": appointment["status"],
        }, "note": "Confirm the booking to the user with the appointment ID, time, provider and location."}
    if result.get("error_code") == "slot_taken":
        session.flow_data["offered"].pop(slot_id, None)
        session.flow_data["selected"] = None
        return {"success": False, "outcome": "slot_taken", "error": "That slot was just taken and was not booked.",
                "remaining_slots": remaining_slots(session)}
    return result


def remaining_slots(session: Session):
    return describe_slots(list(session.flow_data.get("offered", {}).values()), session.flow_data.get("names", {}))


FUNCTIONS = {
    "search_patient": search_patient,
    "use_verified_patient": use_verified_patient,
    "confirm_zip": confirm_zip,
    "find_availability": find_availability,
    "select_slot": select_slot,
    "choose_another_slot": choose_another_slot,
    "book_appointment": book_appointment,
}


def schema(name: str, description: str, properties: Dict[str, Any], required=()) -> Dict[str, Any]:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
    }}


SCHEMAS = {
    "search_patient": schema(
        "search_patient", "Look up the patient by phone number and date of birth.",
        {"phone": {"type": "string", "description": "As the user gave it, e.g. 555-0101."},
         "date_of_birth": {"type": "string", "description": "YYYY-MM-DD."}},
        required=("phone", "date_of_birth"),
    ),
    "use_verified_patient": schema(
        "use_verified_patient", "Continue with the patient already verified earlier in this conversation.", {},
    ),
    "confirm_zip": schema(
        "confirm_zip", "Identify the patient by zip code when several records matched.",
        {"zip_code": {"type": "string"}}, required=("zip_code",),
    ),
    "find_availability": schema(
        "find_availability", "Find open appointment slots for the verified patient.",
        {"specialty": {"type": "string", "enum": SPECIALTIES}, "location": {"type": "string", "enum": LOCATIONS}},
        required=("specialty",),
    ),
    "select_slot": schema(
        "select_slot", "Hold the slot the user chose, so you can ask them to confirm it.",
        {"slot_id": {"type": "string", "description": "A slot_id from the latest slot list."}}, required=("slot_id",),
    ),
    "choose_another_slot": schema(
        "choose_another_slot", "The user wants a different slot instead of the one held.", {},
    ),
    "book_appointment": schema(
        "book_appointment",
        "Book the held slot. Call only after the user has explicitly confirmed this exact slot in their last message.",
        {},
    ),
}
