"""provider_lookup flow functions."""

from typing import Any, Dict, Optional

from agent.session import Session
from services.scheduling import LOCATIONS, SPECIALTIES, call_api


def search_providers(session: Session, specialty: Optional[str] = None, location: Optional[str] = None) -> Dict[str, Any]:
    """GET /providers. Outcome `found` completes the flow; `none` stays so the user can search again."""
    params = {key: value for key, value in (("specialty", specialty), ("location", location)) if value}
    result = call_api(session, "GET", "/providers", params=params)
    if not result["success"]:
        return result
    providers = [
        {"name": p["name"], "specialty": p["specialty"], "locations": p["locations"], "visit_types": p["modalities"]}
        for p in result["providers"]
    ]
    return {"success": True, "outcome": "found" if providers else "none", "providers": providers}


FUNCTIONS = {
    "search_providers": search_providers,
}

SCHEMAS = {
    "search_providers": {
        "type": "function",
        "function": {
            "name": "search_providers",
            "description": "Search providers. Pass a specialty, a location, or both.",
            "parameters": {
                "type": "object",
                "properties": {
                    "specialty": {"type": "string", "enum": SPECIALTIES},
                    "location": {"type": "string", "enum": LOCATIONS},
                },
                "additionalProperties": False,
            },
        },
    },
}
