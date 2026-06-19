# 021 — Replaceable events

**Previous commit**: 0653161

## What changed

Implemented the replaceable event policy from NIP-01. For kinds 0, 3,
and 10000–19999, only the latest event per `pubkey`+`kind` is stored.
Older arrivals are discarded. Same-timestamp ties are broken by lowest
event id (first in lexical order).

## Why

NIP-01: "for kind `n` such that `10000 <= n < 20000 || n == 0 || n == 3`,
events are replaceable, which means that, for each combination of `pubkey`
and `kind`, only the latest event MUST be stored by relays."

## Decisions made

- **Policy lives in `relay/event.py`, not storage.** `is_replaceable()`
  classifies the event kind. The server decides which storage method to
  call. `EventStorage` provides the mechanism (`store_replaceable`) but
  doesn't decide when to use it. This separation keeps the storage layer
  protocol-agnostic.

- **`store_replaceable` naming convention.** Names the method after the
  event type, not the side effect. Sets up a consistent pattern for
  `store_addressable` (parameterized replaceable events).

## Next step

Ephemeral events (kinds 20000–29999) — broadcast only, no storage.
