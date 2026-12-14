from typing import Any, Dict

from agent.session import Session
from services.scheduling import describe_slot
from services.tool_schema import function_schema


def select_slot(session: Session, slot_id: str) -> Dict[str, Any]:
    """Hold one of the offered slots (flow_data["selected"]) for confirmation. Anything else is refused."""
    offered = session.flow_data.get("offered", {})
    if slot_id not in offered:
        return {"success": False, "error": f"{slot_id} is not one of the slots offered. Use a slot_id from the list."}
    session.flow_data["selected"] = slot_id
    return {"success": True, "outcome": "selected", "slot": describe_slot(offered[slot_id], session.flow_data["names"])}


SCHEMA = function_schema(
    "select_slot", "Hold the slot the user chose, so you can ask them to confirm it.",
    {"slot_id": {"type": "string", "description": "A slot_id from the latest slot list."}}, required=("slot_id",),
)
