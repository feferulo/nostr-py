# 010 — Document nak integration testing

**Previous commit**: b8ece22

## What changed

Added Rule 10 to INSTRUCTIONS.md documenting how to use `nak` (the nostr
army knife) for manual integration testing against the relay.

The relay was successfully tested with `nak` v0.19.13:
- `nak event -k 1 -c "hello"` — published events accepted correctly.
- `nak req -k 1 --limit 5` — returned stored events, newest first.
- `nak req -k 0` — returned empty when no matching events exist.
- `nak event -k 0` then `nak req -k 0` — different kinds stored and
  filtered correctly.

## Why

Integration testing with a real third-party Nostr client verifies things
the unit tests cannot: wire-format compatibility, real Schnorr signatures
from a different implementation (Go's secp256k1 vs our Python coincurve),
and end-to-end behavior. Documenting how to run these tests makes it
repeatable.

## Decisions made

- **Manual integration tests, not automated.** Running `nak` requires
  a separate process for the relay and isn't easily parallelized with
  pytest. Automating it would add complexity without a test demanding it.
- **Fixed port 9700 for integration testing.** Arbitrary choice, documented
  so it's consistent.

## Next step

NOTICE messages for malformed input, or starting on a basic client.
