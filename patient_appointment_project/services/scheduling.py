"""Shared helpers for flow functions: one API wrapper with outage handling, the supported values, and display formatting.
Flow functions call these instead of repeating the logic."""

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from agent.session import Session
from api import client
from services.handoff import handoff

SPECIALTIES = ["primary_care", "dermatology"]
LOCATIONS = ["downtown", "uptown", "lakeside"]

OUTAGE_UTTERANCE = (
    "I'm sorry, our scheduling system is unavailable right now, so I can't complete this. "
    "I've passed your request to our staff, who will follow up with you."
)


def call_api(session: Session, method: str, path: str, params: Optional[dict] = None,
             body: Optional[dict] = None) -> Dict[str, Any]:
    """client.request, plus: a 503 hands off to a human with reason api_failure (decided by code, not the model).
    If the handoff succeeds the session ends; if the API is fully unreachable, the error goes back to the model."""
    result = client.request(method, path, params=params, body=body)
    if not result["success"] and result["status"] == 503:
        handed_off = handoff(session, "api_failure", f"Scheduling API returned 503 on {method} {path}.", OUTAGE_UTTERANCE)
        if handed_off["success"]:
            return {"success": False, "error_code": "api_failure", "error": "Scheduling system down; handed off."}
    return result


def normalize_phone(phone: str) -> str:
    """'5550101', '(555) 0101' or '555 0101' -> '555-0101', the format the API stores. Other lengths pass through."""
    digits = re.sub(r"\D", "", phone)
    return f"{digits[:3]}-{digits[3:]}" if len(digits) == 7 else phone.strip()


def format_time(iso: str) -> str:
    """'2026-12-21T09:00:00-05:00' -> 'Mon Dec 21, 9:00 AM'."""
    return datetime.fromisoformat(iso).strftime("%a %b %d, %-I:%M %p")


def provider_names() -> Dict[str, str]:
    """providerId -> name, so slots can show who the appointment is with. Empty if the lookup fails."""
    result = client.request("GET", "/providers")
    return {p["providerId"]: p["name"] for p in result.get("providers", [])} if result["success"] else {}


def describe_slot(slot: Dict[str, Any], names: Dict[str, str]) -> Dict[str, Any]:
    """What the model sees for a slot: only fields from the API, made readable."""
    return {
        "slot_id": slot["slotId"],
        "provider": names.get(slot["providerId"], slot["providerId"]),
        "specialty": slot["specialty"],
        "location": slot["location"],
        "time": format_time(slot["startTime"]),
    }


def describe_slots(slots: List[Dict[str, Any]], names: Dict[str, str]) -> List[Dict[str, Any]]:
    return [describe_slot(slot, names) for slot in slots]


def remaining_slots(session: Session) -> List[Dict[str, Any]]:
    """The slots still on offer in this booking (flow_data["offered"]), ready to show."""
    return describe_slots(list(session.flow_data.get("offered", {}).values()), session.flow_data.get("names", {}))
