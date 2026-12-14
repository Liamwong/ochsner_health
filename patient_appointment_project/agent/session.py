"""State the code owns for one conversation. Tools read and write it; the model never sees it directly."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class Session:
    patient_id: Optional[str] = None  # set once the patient is verified; attached to API calls by code
    handoff_id: Optional[str] = None  # set by a successful handoff, which ends the conversation
    handoff_utterance: Optional[str] = None  # what the assistant says to the user as it hands off

    @property
    def ended(self) -> bool:
        return self.handoff_id is not None
