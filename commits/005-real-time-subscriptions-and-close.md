# 005 — Real-time subscriptions and CLOSE

**Previous commit**: 98b6593

## What changed

The relay now supports the full NIP-01 client message lifecycle:

1. **Real-time subscriptions** — after sending stored events and EOSE for
   a REQ, the relay keeps the subscription open. When a new event is
   accepted that matches a subscription's filters, it is pushed to the
   subscriber as `["EVENT", <sub_id>, <event>]`.

2. **CLOSE** — a client sends `["CLOSE", <sub_id>]` to terminate a
   subscription. After CLOSE, new matching events are no longer pushed.

3. **`server.uri` property** — `RelayServer` now exposes a `uri` property
   (`ws://<host>:<port>`) used by all tests, replacing the duplicated
   f-string construction.

New tests:
- `test_new_event_pushed_to_matching_subscription` — two connections:
  subscriber opens a REQ, publisher sends a matching event, subscriber
  receives it in real time.
- `test_close_stops_subscription` — subscriber opens and closes a REQ,
  then a matching event is published. Subscriber receives nothing.

## Why

NIP-01 defines subscriptions as persistent: "the relay [...] will send
events that match the filter in real time." Without this, clients can only
poll. CLOSE is the counterpart that lets clients manage their subscription
lifecycle.

## Decisions made

- **Subscriptions tracked per connection as `{websocket: {sub_id: filters}}`.**
  Simple dict-of-dicts. The outer dict is cleaned up in a `try/finally`
  when the connection closes, so disconnects don't leak subscriptions.
- **`_notify_subscribers` iterates all connections.** This is O(connections
  × subscriptions) per event. Fine for now; if a test reveals a
  performance need, we'll index differently.
- **`server.uri` added as a property.** Removes duplication across all
  tests. Hardcodes `ws://` since the server only supports plain WebSocket
  — `wss://` would be added when a test demands TLS.
- **CLOSE silently ignores unknown sub_ids** (`dict.pop` with default).
  NIP-01 doesn't specify error behavior for closing a non-existent
  subscription.

## Next step

With all three client message types implemented, the core NIP-01 relay is
functionally complete. Next candidates: `#<tag>` filter matching,
duplicate event handling (OK with `duplicate:` prefix), or starting on a
basic client.
