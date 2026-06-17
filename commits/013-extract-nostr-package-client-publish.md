# 013 — Extract nostr package and client publish

**Previous commit**: aafb367

## What changed

1. **Created `nostr/` package** with shared protocol primitives extracted
   from `relay/event.py` and `tests/relay/test_event.py`:
   - `compute_event_id` — NIP-01 event id computation.
   - `verify_signature` — Schnorr signature verification via secp256k1 FFI.
   - `make_event` — builds and signs a complete NIP-01 event.

2. **`relay/event.py` now imports from `nostr.event`** instead of defining
   its own `compute_event_id` and `verify_signature`. It keeps
   relay-specific logic: `matches_filter` and `validate_event`.

3. **`client/client.py` implements `publish`** — builds a signed event
   using `nostr.event.make_event` and sends it to the relay, returning
   the OK response.

4. **All test imports updated** to use `from nostr.event import make_event`
   instead of importing from the test helper.

New test:
- `test_client_publishes_event` — the client publishes a kind-1 event
  and receives `["OK", <id>, true, ""]` from the relay.

## Why

Both the relay and client need to compute event ids, sign events, and
verify signatures. Duplicating this code across packages would violate
DRY and create divergence risk. The test demanding `client.publish()`
was the signal to extract shared code (Rule 2).

## Decisions made

- **Package named `nostr/`, not `core/`.** Reads naturally as an import
  (`from nostr.event import ...`) and describes what it contains.
- **`make_event` moved from test helper to `nostr.event`.** It was always
  production-quality code living in a test file. Now it's importable by
  both the client and tests.
- **Client generates a random key if none provided.** `PrivateKey()` with
  no args generates a random key. This keeps the simple case simple while
  allowing key injection for tests or persistent identities.

## Next step

Client subscribes to events (REQ + receive), which will exercise the
other direction of the protocol.
