# 014 — Client subscribe and receive events

**Previous commit**: 9508230

## What changed

The client now supports subscribing to events and receiving them:

- **`subscribe(sub_id, *filters)`** — sends a REQ to the relay and
  consumes messages until EOSE. Any events received during the initial
  query are queued internally.
- **`next_event()`** — returns the next event from any subscription,
  either from the internal queue (filled during subscribe) or by reading
  the next message from the WebSocket.

New test:
- `test_client_subscribes_and_receives_event` — subscriber opens a
  subscription, publisher sends a matching event, subscriber receives
  it via `next_event()`.

## Why

Subscribing is the other half of the client protocol. Without it, the
client can only write (publish) but not read. This completes the basic
client lifecycle: connect, publish, subscribe, receive.

## Decisions made

- **`asyncio.Queue` for buffering events.** The `subscribe` method may
  receive stored events before EOSE that the caller hasn't consumed yet.
  A queue decouples receiving from consuming.
- **`next_event` checks queue first, then reads from WebSocket.** Simple
  and correct for sequential use. A more robust client would need a
  background reader task, but no test demands that yet.
- **`subscribe` accepts variadic filters** matching the NIP-01 REQ format
  which supports multiple filters per subscription.

## Next step

Client CLOSE (unsubscribe), or end-to-end integration tests using both
client and relay together for more complex scenarios.
