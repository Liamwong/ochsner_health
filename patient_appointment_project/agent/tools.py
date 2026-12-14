"""The agent's general tools, plus the dispatcher that also runs flow functions (flows/<flow>/functions).

To add a general tool: write the function, add its schema to TOOLS, and register it in FUNCTIONS.
What the model sees depends on where the session is (tools_for): general tools everywhere, start_flow only
outside a flow, exit_flow and the current step's flow functions only inside one.

Every tool takes the Session first, then the model's arguments, and returns a dict with a `success` key.
Errors come back as {"success": False, "error": "..."} so the model can read them and recover; tools should not raise.
Tools are thin: the model picks the arguments, and the real work happens in services/, which code can call directly.
"""

from typing import Any, Dict, List

from agent import flows
from agent.session import Session
from services.handoff import HANDOFF_REASONS, handoff

FLOWS = flows.load_flows(flows.FLOWS_DIR)


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def handoff_tool(session: Session, reason: str, summary: str, utterance: str) -> Dict[str, Any]:
    return handoff(session, reason, summary, utterance)


def start_flow(session: Session, name: str) -> Dict[str, Any]:
    return flows.start(FLOWS, session, name)


def exit_flow(session: Session, reason: str) -> Dict[str, Any]:
    left = session.flow
    flows.leave(session)
    return {"success": True, "left_flow": left, "reason": reason}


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
    {
        "type": "function",
        "function": {
            "name": "start_flow",
            "description": "Start the flow that matches what the user wants. The flows are listed in the system prompt.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Flow name, exactly as listed."}},
                "required": ["name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "exit_flow",
            "description": (
                "Leave the current flow when the user wants something it doesn't cover. Afterwards you can "
                "start another flow, hand off, or answer directly."
            ),
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string", "description": "Short reason, for the logs."}},
                "required": ["reason"],
                "additionalProperties": False,
            },
        },
    },
]

FUNCTIONS = {
    "handoff": handoff_tool,
    "start_flow": start_flow,
    "exit_flow": exit_flow,
}


def tools_for(session: Session) -> List[Dict[str, Any]]:
    """The tools the model may use right now. Code decides this, not the prompt.
    Outside a flow: every general tool except exit_flow. Inside: every general tool except start_flow,
    plus the current step's flow functions (none yet if the step awaits the user's next message)."""
    step = flows.current_step(FLOWS, session)
    if step is None:
        hidden = {"exit_flow"} if FLOWS else {"exit_flow", "start_flow"}
        return [tool for tool in TOOLS if tool["function"]["name"] not in hidden]
    general = [tool for tool in TOOLS if tool["function"]["name"] != "start_flow"]
    return general + [FLOWS[session.flow].schemas[name] for name in flows.step_functions_offered(step, session)]


def execute_function(function_name: str, arguments: Dict[str, Any], session: Session) -> Dict[str, Any]:
    """Dispatch a tool call, then move the flow on from the result's outcome. Never raises: errors go to the model.

    Only tools offered at this point (tools_for) can run, so a model can't call a step's function out of turn.
    """
    flow_funcs = FLOWS[session.flow].functions if session.flow else {}
    if function_name not in FUNCTIONS and not any(function_name in flow.functions for flow in FLOWS.values()):
        return {"success": False, "error": f"Unknown function: {function_name}"}
    if function_name not in {tool["function"]["name"] for tool in tools_for(session)}:
        return {"success": False, "error": f"{function_name} is not available at this point in the conversation"}
    func = FUNCTIONS.get(function_name) or flow_funcs[function_name]
    try:
        result = func(session, **arguments)
    except TypeError as e:
        return {"success": False, "error": f"Invalid arguments for {function_name}: {e}"}
    except Exception as e:
        return {"success": False, "error": f"{function_name} failed: {e}"}
    if function_name in flow_funcs:
        flows.advance(FLOWS, session, result)
    return result
