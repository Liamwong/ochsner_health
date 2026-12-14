---
summary: Show the open slots and let the patient pick one.
functions: [select_slot, find_availability]
transitions:
  selected: confirm_booking
---
Show the slots from the latest result as a numbered list: time, provider and location. Show only those slots, exactly as returned.

- When the user picks one (by number, time or provider), call select_slot with its slot_id.
- If they want a different specialty or location, call find_availability again.
- If a booking just failed because the slot was taken, say so plainly, then show the remaining slots. If none remain, offer a new search or a handoff (reason no_availability).
