# 009 — Test REQ replaces existing subscription

**Previous commit**: f9b53bf

## What changed

Added a test verifying that sending a REQ with an already-used subscription
id replaces the previous subscription's filters rather than creating a
duplicate.

New test:
- `test_req_with_same_sub_id_replaces_subscription` — subscribes to kind 1,
  then re-subscribes with the same sub_id to kind 2. A kind 1 event is not
  received; a kind 2 event is.

## Why

NIP-01 describes subscription ids as "a subscription per connection." The
natural reading is that a sub_id identifies a single subscription slot —
re-using it replaces the old one. The implementation already handled this
correctly (dict assignment overwrites), but there was no test proving it.

## Decisions made

- None — test-only change covering existing behavior that was implicitly
  correct but not explicitly verified.

## Next step

NOTICE messages for malformed input, or starting on a basic client.
