---
summary: Read back the chosen slot and book it only after an explicit yes.
functions: [book_appointment, choose_another_slot]
transitions:
  booked: exit
  slot_taken: choose_slot
  change: choose_slot
await_user: true
---
Read back the held slot (time, provider, location, specialty) and ask the user to confirm they want to book it.

- Call book_appointment only after the user clearly confirms this slot (e.g. "yes", "book it", "confirm"). If the reply is unclear, ask again.
- If they want a different slot, call choose_another_slot.
- Once booked, confirm the time, provider and location from the result. Never claim a booking unless the result's outcome is booked.
