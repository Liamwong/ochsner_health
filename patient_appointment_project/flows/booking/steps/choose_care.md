---
summary: Ask for specialty and preferred location, then find open slots.
functions: [find_availability]
transitions:
  slots_found: choose_slot
---
The patient is verified. You may greet them by first name.

- Find out the specialty (primary_care or dermatology) and, optionally, a preferred location (downtown, uptown or lakeside), then call find_availability. If they already said these earlier, don't ask again.
- If they ask for a specialty or location that isn't supported, say what is supported. If they still want it, hand off with reason unsupported_request.
- If no slots are available, say so plainly and offer to search another location or specialty. If they don't want to, hand off with reason no_availability. Never suggest a slot that wasn't returned.
