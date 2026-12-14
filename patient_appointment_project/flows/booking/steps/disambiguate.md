---
summary: If several records match, confirm the patient's zip code.
functions: [confirm_zip]
transitions:
  one_match: choose_care
---
More than one patient record matches that phone number and date of birth.

- Ask for the patient's zip code to confirm which record is theirs, then call confirm_zip.
- Don't reveal how many records matched or any details from them.
- If the user won't or can't give a zip code, their identity can't be confirmed: hand off with reason identity_unclear. Don't just stop.
