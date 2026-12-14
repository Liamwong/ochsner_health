"""State the code owns for one conversation. Tools read and write it; the model never sees it directly."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Session:
    patient_id: Optional[str] = None  # set once the patient is verified; attached to API calls by code
    patient_first_name: Optional[str] = None  # the only patient detail the model sees, for greeting
    identity_misses: int = 0  # failed phone + DOB lookups; the second one hands off (identity_unclear)
    booked_appointment_ids: List[str] = field(default_factory=list)  # internal proof of bookings; never shown to the user
    handoff_id: Optional[str] = None  # set by a successful handoff, which ends the conversation
    handoff_utterance: Optional[str] = None  # what the assistant says to the user as it hands off
    flow: Optional[str] = None  # current flow; None means general mode (catalog, start_flow)
    step: Optional[str] = None  # current step within the flow
    flow_data: Dict[str, Any] = field(default_factory=dict)  # e.g. offered slots; dropped when the flow ends
    user_turn: int = 0  # user messages so far; counted by the agent loop
    step_entered_turn: int = 0  # user_turn when the current step was entered (for steps with await_user)

    @property
    def ended(self) -> bool:
        return self.handoff_id is not None
