# 023 — KindType enum and undefined kind rejection

**Previous commit**: 1d281b8

## What changed

Replaced the `is_replaceable` and `is_ephemeral` functions with a
`KindType` enum and `kind_type()` classifier in `relay/event.py`.
The server now uses `match`/`case` on the enum for event routing.

Events with kinds outside all NIP-01 defined ranges are now rejected
with `["OK", id, false, "invalid: unsupported event kind"]`.

## Why

NIP-01 defines explicit kind ranges for REGULAR, REPLACEABLE,
EPHEMERAL, and ADDRESSABLE events. Kinds outside these ranges are
undefined by the spec. Rejecting them makes the relay's behavior
explicit rather than silently storing unknown kinds.

The enum centralizes kind classification and makes the server's
branching logic readable via `match`/`case`.

## Decisions made

- **`KindType` and `kind_type()` live in `relay/event.py`, not
  `nostr/event.py`.** Kind classification drives relay storage policy,
  not shared protocol behavior. The client has no reason to classify
  kinds this way.

- **UNDEFINED kinds are rejected, not stored.** The relay only handles
  kinds it understands per NIP-01. This is stricter than the spec
  requires ("these are just conventions") but makes behavior explicit.

- **REGULAR is an explicit classification.** Matches the NIP-01
  definition (`1000 <= n < 10000 || 4 <= n < 45 || n == 1 || n == 2`)
  rather than being a catch-all for "everything else."

## Next step

Addressable events (kinds 30000–39999) — replaceable by
`pubkey`+`kind`+`d` tag.
