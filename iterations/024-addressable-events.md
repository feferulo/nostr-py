# 024 — Addressable events

**Previous commit**: d2a8b37

## What changed

Implemented addressable event policy for kinds 30000–39999. For each
combination of `pubkey`, `kind`, and `d` tag value, only the latest
event is stored. Events with different `d` tag values coexist
independently.

Added a `d_tag` column to the events table and a `store_addressable`
method to `EventStorage`.

## Why

NIP-01: "for kind `n` such that `30000 <= n < 40000`, events are
addressable by their kind, pubkey and d tag value -- which means that,
for each combination of kind, pubkey and the d tag value, only the
latest event MUST be stored by relays."

## Decisions made

- **`d_tag` column in the events table.** Extracted from the event's
  tags on insert. Enables efficient lookup for addressable replacement
  without parsing JSON tags on every query.

- **`_extract_d_tag` as a static helper.** Used by both `add()` (to
  populate the column) and `store_addressable()` (to find the
  replacement key). Defaults to empty string when no `d` tag is
  present, matching the spec's convention.

- **Same timestamp tiebreak as replaceable.** NIP-01 line 101 applies
  to both: lowest id wins.

## Next step

All NIP-01 kind-range policies are now implemented. Next: stress
tests to establish performance baselines.
