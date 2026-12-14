from typing import Any, Dict

from agent.session import Session
from services.scheduling import remaining_slots
from services.tool_schema import function_schema


def choose_another_slot(session: Session) -> Dict[str, Any]:
    """Release the held slot and go back to the slot list without booking."""
    session.flow_data["selected"] = None
    return {"success": True, "outcome": "change", "slots": remaining_slots(session)}


SCHEMA = function_schema(
    "choose_another_slot", "The user wants a different slot instead of the one held.", {},
)
