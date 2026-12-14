---
entry: identify_patient
description: >-
  Book a new appointment, e.g. "I want to book a primary care appointment". Verifies the patient first.
---
Identity is verified before any availability is shown. Code holds the patient record, the offered slots and
the held slot; the model only sees the first name and what it is allowed to show. book_appointment exists only
in confirm_booking and books the held slot, so the model can't book an unoffered slot.
