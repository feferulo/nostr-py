# 025 — Event structural validation

**Previous commit**: 64434a3

## What changed

Events are now validated for the presence of all 7 required fields
(`id`, `pubkey`, `created_at`, `kind`, `tags`, `content`, `sig`)
before any further processing. Missing fields return a clean error
response instead of crashing the connection handler.

## Why

NIP-01 defines events as having all 7 fields. Previously, a malformed
event (e.g., missing `content`) would cause a `KeyError` in
`compute_event_id`, crashing the connection handler and dropping the
WebSocket with a 1011 internal error.

## Decisions made

- **Missing `id` gets NOTICE, not OK.** The OK response format requires
  the event id (`["OK", <event_id>, ...]`). If `id` is absent, the
  server cannot form a valid OK, so it sends a NOTICE instead. The
  `id` check lives in the server (which needs it for response
  formatting), not in `validate_event` (which only raises
  `ValidationError`).

- **Other missing fields get OK false.** When `id` is present but other
  fields are missing, the server can form a proper OK response with
  `"invalid: missing fields: ..."`.

## Next step

Message array structure validation (bounds checking on `message[0]`,
`message[1]`, etc.).
