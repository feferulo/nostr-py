# 026 — Message array bounds checking

**Previous commit**: 2b3c348

## What changed

Added bounds checking for client messages before accessing array
elements. All messages must be JSON arrays with at least 2 elements.
REQ additionally requires at least 3 (type, sub_id, and one filter).
Malformed messages get a NOTICE response and the connection survives.

## Why

Previously, messages like `["EVENT"]`, `["CLOSE"]`, or `["REQ", "sub1"]`
would cause an `IndexError` that crashed the connection handler,
dropping the WebSocket with a 1011 internal error.

## Decisions made

- **Minimum 2 elements for all messages, 3 for REQ.** NIP-01 defines
  EVENT as `["EVENT", <event>]` (2), REQ as `["REQ", <sub_id>,
  <filter>, ...]` (3+), and CLOSE as `["CLOSE", <sub_id>]` (2). The
  general check catches most cases; REQ gets an additional check.

- **Also validates that the message is a list.** A JSON string or
  number that parses successfully but isn't an array would crash on
  `message[0]`. The `isinstance(message, list)` check handles this.

## Next step

Missing test coverage: multi-filter OR and multi-condition AND tests.
