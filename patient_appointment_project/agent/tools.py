"""The agent's tools. To add one: write the function, add its schema to TOOLS, and register it in FUNCTIONS.

Every tool takes the Session first, then the model's arguments, and returns a dict with a `success` key.
Errors come back as {"success": False, "error": "..."} so the model can read them and recover; tools should not raise.
Tools are thin: the model picks the arguments, and the real work happens in services/, which code can call directly.
"""

from typing import Any, Dict

from agent.session import Session
from services.handoff import HANDOFF_REASONS, handoff


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def handoff_tool(session: Session, reason: str, summary: str, utterance: str) -> Dict[str, Any]:
    return handoff(session, reason, summary, utterance)


# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function-calling format)
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "handoff",
            "description": (
                "Hand the conversation to a human staff member. Ends the conversation once it succeeds. "
                "Pick the reason that fits best:\n"
                + "\n".join(f"- {name}: {when}" for name, when in HANDOFF_REASONS.items())
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "enum": list(HANDOFF_REASONS)},
                    "summary": {
                        "type": "string",
                        "description": "One or two sentences for staff on what the user needs. "
                                       "Never include phone numbers, dates of birth or other identifiers.",
                    },
                    "utterance": {
                        "type": "string",
                        "description": "Your final message to the user: briefly say why you are handing off and "
                                       "that a staff member will follow up. No reference number; the system adds it.",
                    },
                },
                "required": ["reason", "summary", "utterance"],
                "additionalProperties": False,
            },
        },
    },
]

FUNCTIONS = {
    "handoff": handoff_tool,
}


def execute_function(function_name: str, arguments: Dict[str, Any], session: Session) -> Dict[str, Any]:
    """Dispatch a tool call. Never raises: errors are returned to the model."""
    func = FUNCTIONS.get(function_name)
    if func is None:
        return {"success": False, "error": f"Unknown function: {function_name}"}
    try:
        return func(session, **arguments)
    except TypeError as e:
        return {"success": False, "error": f"Invalid arguments for {function_name}: {e}"}
    except Exception as e:
        return {"success": False, "error": f"{function_name} failed: {e}"}
