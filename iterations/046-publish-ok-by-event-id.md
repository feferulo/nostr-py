# 046 — Correlate publish OK by event id

**Previous commit**: ff4493df5882d0040b7583df71e753538012d437

## What changed

`publish()` no longer waits on a shared `_ok_queue`. Each call registers
an `asyncio.Future` keyed by the outgoing event id before `send`; the
background reader resolves that Future when it sees
`["OK", <same id>, ...]`.

Incorporates the reviewer's
`test_concurrent_publish_returns_the_callers_own_ok` (with
`_DelayedPublishTransport`) that forced OK cross-delivery.

## Why

NIP-01 OK echoes the event id. With two concurrent `publish()` calls on
one connection, a FIFO OK queue can hand A's confirmation to B (and
vice versa) when resume order after write differs from wire/relay order.

## Decisions made

- **Future per event id (same pattern as EOSE waiters).** Minimal change
  from the shared queue; correlation is explicit and matches the NIP-01
  field.
- **Register the waiter before `send(EVENT)`.** Same race-avoidance as
  EOSE registration before REQ.

## Next step

Handle relay `CLOSED` / `NOTICE` during subscribe (upstream issue #1).
