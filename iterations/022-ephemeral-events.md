# 022 — Ephemeral events

**Previous commit**: 3bcab28

## What changed

Ephemeral events (kinds 20000–29999) are now broadcast to matching
subscribers but not stored. A subsequent REQ will not return them.

## Why

NIP-01: "for kind `n` such that `20000 <= n < 30000`, events are
ephemeral, which means they are not expected to be stored by relays."

## Decisions made

- **No storage method for ephemeral events.** The server skips the
  storage call entirely. There is no `store_ephemeral` — the absence
  of storage is the behavior.

## Next step

Addressable events (kinds 30000–39999) — replaceable by
`pubkey`+`kind`+`d` tag.
