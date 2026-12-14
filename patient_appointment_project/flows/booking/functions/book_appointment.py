from typing import Any, Dict

from agent.session import Session
from services.handoff import handoff
from services.scheduling import call_api, describe_slot, remaining_slots
from services.tool_schema import function_schema

UNCONFIRMED_UTTERANCE = (
    "I'm sorry, I couldn't confirm whether your appointment was booked. "
    "I've passed this to our staff, who will check and follow up with you."
)


def book_appointment(session: Session) -> Dict[str, Any]:
    """POST /appointments for the held slot, with confirmed: true. Takes no arguments, so it can only book the
    slot code is holding, and only the confirm step offers it.

    Code, not the model, decides the booking succeeded: the response must carry an appointment ID with status
    `scheduled` for this patient, provider and location. The ID is kept on the session for traces and never shown.
    Outcomes: booked (completes the flow) or slot_taken (back to the slot list, minus that slot). A response that
    can't be confirmed hands off (api_failure), since we can't tell whether a booking exists."""
    slot_id = session.flow_data.get("selected")
    if not slot_id:
        return {"success": False, "error": "No slot is selected."}
    slot = session.flow_data["offered"][slot_id]
    body = {"patientId": session.patient_id, "slotId": slot_id, "confirmed": True}
    result = call_api(session, "POST", "/appointments", body=body)

    if result["success"]:
        appointment = result.get("appointment") or {}
        expected = {"patientId": session.patient_id, "providerId": slot["providerId"], "location": slot["location"]}
        if (appointment.get("appointmentId") and appointment.get("status") == "scheduled"
                and all(appointment.get(key) == value for key, value in expected.items())):
            session.booked_appointment_ids.append(appointment["appointmentId"])
            return {"success": True, "outcome": "booked",
                    "appointment": describe_slot(slot, session.flow_data["names"]),
                    "note": "Confirm the booking to the user with the time, provider, location and specialty."}
        handed_off = handoff(session, "api_failure",
                             "Booking request returned success but the appointment could not be confirmed.",
                             UNCONFIRMED_UTTERANCE)
        return {"success": False, "error_code": "unconfirmed_booking",
                "error": "Booking could not be confirmed." + (" Handed off." if handed_off["success"] else "")}

    if result.get("error_code") == "slot_taken":
        session.flow_data["offered"].pop(slot_id, None)
        session.flow_data["selected"] = None
        return {"success": False, "outcome": "slot_taken", "error": "That slot was just taken and was not booked.",
                "remaining_slots": remaining_slots(session)}
    return result


SCHEMA = function_schema(
    "book_appointment",
    "Book the held slot. Call only after the user has explicitly confirmed this exact slot in their last message.",
    {},
)
