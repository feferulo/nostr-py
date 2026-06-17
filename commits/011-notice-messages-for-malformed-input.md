# 011 — NOTICE messages for malformed input

**Previous commit**: 1598f35

## What changed

The relay now sends `["NOTICE", <message>]` responses for malformed input
instead of silently ignoring it or crashing the connection:

- **Invalid JSON** — responds with `["NOTICE", "error: invalid JSON"]` and
  continues processing further messages on the same connection.
- **Unknown message type** — responds with
  `["NOTICE", "error: unknown message type '<type>'"]`.

New tests:
- `test_unknown_message_type_returns_notice` — sends an unrecognized
  message type, expects a NOTICE back.
- `test_invalid_json_returns_notice` — sends garbage, expects a NOTICE.
- `test_connection_survives_malformed_message` — sends garbage, gets a
  NOTICE, then sends a valid REQ and confirms the connection still works.

## Why

NIP-01 defines NOTICE as a relay-to-client message for human-readable
messages. Without error handling, invalid JSON caused an unhandled
exception that killed the connection handler (websockets returned a 1011
internal error close frame). This is hostile to clients.

## Decisions made

- **`try/except` around `json.loads` with `continue`.** The inner try/catch
  handles the parse error, sends a NOTICE, and continues the message loop.
  This is the minimum change — no restructuring of the handler.
- **`else` branch on the message type dispatch.** Unknown types fall through
  to an else clause that sends a NOTICE. Previously they were silently
  ignored.
- **NOTICE messages use `error:` prefix.** NIP-01 doesn't define NOTICE
  prefixes, but using `error:` is consistent with the machine-readable
  prefix convention used in OK messages.

## Next step

Starting on a basic client, or exploring NIP-11 (relay information document).
