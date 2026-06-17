# 007 — Duplicate event handling

**Previous commit**: 37963fb

## What changed

The relay now detects duplicate events and handles them per NIP-01:

- When a client sends an event the relay already has (same `id`), it
  responds with `["OK", <id>, true, "duplicate: already have this event"]`
  instead of storing it again.
- The event is not appended to storage a second time.
- Subscribers are not notified of duplicate events.

New test:
- `test_duplicate_event_returns_ok_with_duplicate_prefix` — sends the same
  event twice, asserts the second OK carries the `duplicate:` prefix, and
  confirms a subsequent REQ returns only one copy.

## Why

NIP-01 defines `duplicate` as one of the standardized OK message prefixes.
Without this, the relay would store the same event multiple times, bloating
storage and returning duplicates in REQ results.

## Decisions made

- **`_event_ids` set for O(1) duplicate lookup.** A set of event id strings
  alongside the `_events` list. The list is needed for ordered retrieval;
  the set avoids scanning it on every EVENT.
- **Duplicates still return `true` in the OK boolean.** The relay accepted
  the event (it already has it) — it's not an error. This matches the
  NIP-01 examples where `true` is used with the `duplicate` prefix.
- **Duplicates don't trigger `_notify_subscribers`.** Subscribers already
  received the event the first time; re-sending would be noise.

## Next step

REQ replacing an existing subscription with the same sub_id, or starting
on a basic client.
