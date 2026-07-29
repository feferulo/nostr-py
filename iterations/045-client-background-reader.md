# 045 — Client background reader for concurrent subscribe

**Previous commit**: 6a948c97a872268067c296c1517c5dddde0ccd55

## What changed

`NostrClient` now runs a single background `_read_loop` that owns
`ws.recv()` and demultiplexes frames:

- EVENT → per-subscription event queue
- EOSE → per-subscription `asyncio.Event` (so `subscribe` can wait)
- OK → `_ok_queue` (so `publish` no longer calls `recv` itself)

`subscribe` / `next_event` / `publish` only wait on those waiters;
they never call `recv` concurrently.

Incorporates concurrency tests from PR review (including
`_DelayedReqTransport` to force the silent-EOSE-loss interleaving).

## Why

Per-sub event queues (044) demux EVENT payloads, but concurrent
`subscribe()` calls still each drained the socket. That either raises
`ConcurrencyError` (two overlapping `recv`s) or silently drops another
subscription's EOSE and hangs forever. Review feedback on the demux PR
made this concrete with failing tests.

## Decisions made

- **Background reader rather than serializing subscribe.** The API
  allows concurrent REQs on one connection; a mutex around recv would
  still let one drain loop discard another's EOSE. Demux of EOSE (not
  only EVENT) is required.
- **Register the EOSE waiter before `send(REQ)`.** So a fast relay
  reply cannot arrive before the waiter exists.
- **OK goes through the same reader.** Keeps a single `recv` owner even
  when publish and subscribe share a connection.

## Next step

Handle relay `CLOSED` / `NOTICE` during subscribe (upstream issue #1),
or match concurrent `publish` OK responses by event id if that becomes
necessary.
