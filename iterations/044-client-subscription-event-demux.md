# 044 — Client subscription event demultiplexing

**Previous commit**: 1ff7b5a229a3e1c2a30da2e0edf25493952671f4

## What changed

`NostrClient` now demultiplexes incoming EVENT messages by subscription
id:

- **`next_event(sub_id)`** — waits for the next event belonging to that
  subscription only (breaking change: `sub_id` is required).
- **Per-subscription queues** replace the single shared event queue.
- **`subscribe`** creates a queue for the sub_id, breaks only on EOSE
  for that sub_id, and routes interleaved EVENTs for other active
  subscriptions into their queues.
- **`close(sub_id)`** unchanged on the wire; local queue is left in
  place so a post-CLOSE `next_event` can still time out (or surface a
  wrongly pushed event).

New test:
- `test_client_next_event_is_scoped_to_subscription` — two concurrent
  REQs (kinds 1 and 4); reading `next_event("dms")` first returns the
  kind-4 event even though the kind-1 event arrived earlier on the wire.

Addresses upstream issue: Client can't tell which subscription an event
belongs to.

## Why

NIP-01 EVENT frames carry a `subscription_id`. With two REQs on one
connection, a shared queue of bare event dicts discards that id, so the
caller cannot tell which subscription produced an event or wait on just
one of them.

## Decisions made

- **Rejected the issue's suggested shared queue of `(sub_id, event)`
  tuples with an optional filter.** `asyncio.Queue` has no peek;
  skipping non-matching items requires putting them back, which
  reorders them relative to later arrivals. Per-subscription queues
  avoid that.
- **`next_event` takes a required `sub_id` and still returns a bare
  `dict`.** Once the caller names the subscription, returning the id
  again is redundant. An "any subscription → `(sub_id, event)`" waiter
  is left for a future test if needed.
- **Still no background reader task.** Demux happens inside
  `subscribe` / `next_event` when they `recv`, matching the existing
  sequential client model (see iteration 014).

## Next step

Handle relay `CLOSED` / `NOTICE` during `subscribe` so a rejected REQ
does not hang (upstream issue #1), or a background reader if concurrent
`next_event` calls on one connection become necessary.
