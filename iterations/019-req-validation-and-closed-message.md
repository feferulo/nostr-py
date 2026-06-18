# 019 — REQ validation and CLOSED message

**Previous commit**: 1b4fc2d

## What changed

Added input validation for REQ messages and the CLOSED response type:

- Subscription IDs are validated as non-empty and max 64 characters.
- Filter fields `ids`, `authors`, `#e`, and `#p` are validated as exact
  64-character lowercase hex values.
- Invalid REQs now receive a `["CLOSED", sub_id, "invalid: ..."]`
  response per NIP-01, instead of silently proceeding.

Refactored `validate_event` and the new `validate_filter` to raise
`ValidationError` instead of returning error strings. This simplifies
the server's message handler — a single try/except replaces scattered
`if reason is not None` checks and scales better as more validation
steps are added.

Also fixed a latent bug: when filter validation failed, the old
for/else construct broke out of the validation loop but fell through
to the query logic, sending EOSE after CLOSED.

## Why

NIP-01 specifies these constraints:
- "subscription_id is an arbitrary, non-empty string of max length 64 chars"
- "The ids, authors, #e and #p filter lists MUST contain exact
  64-character lowercase hex values"
- "CLOSED messages MUST be sent in response to a REQ when the relay
  refuses to fulfill it"

## Decisions made

- **ValidationError exception instead of return strings.** The caller
  uses a single try/except block instead of checking each validation
  result individually. Both `validate_event` and `validate_filter` now
  follow this pattern for consistency.
- **NIP-01.md stored in the repo.** Avoids repeated web fetches of the
  spec during development.

## Next step

Replaceable events (kinds 0, 3, 10000–19999) — the first of the
kind-range storage policies from NIP-01.
