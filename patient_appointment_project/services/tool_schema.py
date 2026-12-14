"""Builds OpenAI function-calling schemas, so each flow function file doesn't repeat the boilerplate."""

from typing import Any, Dict, Sequence


def function_schema(name: str, description: str, properties: Dict[str, Any],
                    required: Sequence[str] = ()) -> Dict[str, Any]:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(required),
                       "additionalProperties": False},
    }}
