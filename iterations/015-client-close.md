# 015 — Client close (unsubscribe)

**Previous commit**: e66cfae

## What changed

The client now supports `close(sub_id)` which sends `["CLOSE", <sub_id>]`
to the relay, terminating the subscription.

New test:
- `test_client_unsubscribes` — subscriber opens a subscription, closes it,
  then a matching event is published. The subscriber receives nothing.

## Why

CLOSE completes the client-side NIP-01 message lifecycle. Without it,
subscriptions would only end when the connection closes.

## Decisions made

- None — straightforward one-liner that sends the CLOSE message. No
  client-side bookkeeping (e.g. clearing the subscription from a local
  registry) since no test demands it.

## Next step

The client now covers all NIP-01 client messages (EVENT, REQ, CLOSE).
Next candidates: end-to-end integration tests with more complex
scenarios, or NIP-11 (relay information document).
