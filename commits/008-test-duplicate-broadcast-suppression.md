# 008 — Test duplicate broadcast suppression

**Previous commit**: e511894

## What changed

Added a test verifying that duplicate events are not pushed to subscribers.

The previous commit implemented the behavior but only tested the OK
response and storage deduplication. A regression in broadcast suppression
would have been invisible without this test.

New test:
- `test_duplicate_event_not_broadcast_to_subscribers` — a subscriber opens
  a REQ, a publisher sends the same event twice. The subscriber receives
  it once; the second publish produces no broadcast.

## Why

Broadcast suppression is a distinct behavior from the OK response and
storage deduplication. Subscribers receiving the same event twice because
someone re-published it would be a real bug, and it deserves its own test.

## Decisions made

- None — test-only change covering existing behavior.

## Next step

REQ replacing an existing subscription with the same sub_id, or starting
on a basic client.
