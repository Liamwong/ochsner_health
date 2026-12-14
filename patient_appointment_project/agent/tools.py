"""The agent's tools. To add one: write the function, add its schema to TOOLS, and register it in FUNCTIONS.

Every tool returns a dict with a `success` key. Errors come back as {"success": False, "error": "..."}
so the model can read them and recover; tools should not raise.
"""

from typing import Any, Dict


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function-calling format)
# ---------------------------------------------------------------------------

TOOLS = []

FUNCTIONS = {}


def execute_function(function_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch a tool call. Never raises: errors are returned to the model."""
    func = FUNCTIONS.get(function_name)
    if func is None:
        return {"success": False, "error": f"Unknown function: {function_name}"}
    try:
        return func(**arguments)
    except TypeError as e:
        return {"success": False, "error": f"Invalid arguments for {function_name}: {e}"}
    except Exception as e:
        return {"success": False, "error": f"{function_name} failed: {e}"}
