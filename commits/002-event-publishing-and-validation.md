# 002 — Event publishing and validation

**Previous commit**: 726e5c0

## What changed

The relay now handles `["EVENT", <event>]` messages from clients and responds
with `["OK", <event_id>, true|false, <message>]` per NIP-01.

Two validation checks are performed before accepting an event:

1. **Id verification** — the relay recomputes the event id from
   `[0, pubkey, created_at, kind, tags, content]` and checks it matches the
   claimed `id` field.
2. **Signature verification** — the relay verifies the Schnorr signature over
   the event id using the sender's x-only public key.

If either check fails, the relay responds with
`["OK", <id>, false, "invalid: ..."]`.

Three new tests cover this:
- `test_relay_responds_ok_to_event` — valid event gets accepted.
- `test_relay_rejects_event_with_invalid_id` — tampered id gets rejected.
- `test_relay_rejects_event_with_invalid_sig` — bad signature gets rejected.

## Why

NIP-01 specifies: "Relays send OK messages in response to EVENT messages
received from clients." Accepting events without validation would allow
garbage data, so id and signature checks are the minimum viable gate.

## Decisions made

- **`coincurve` promoted to runtime dependency.** It was previously dev-only
  (for test event generation), but the relay itself now needs
  `secp256k1_schnorrsig_verify` to validate incoming events.
- **Used the C FFI directly** (`coincurve._libsecp256k1.lib.secp256k1_schnorrsig_verify`)
  because `coincurve.PublicKey.verify()` only supports ECDSA, not Schnorr.
- **Extracted `relay/event.py`** for validation logic. The server module
  dispatches messages; event validation (crypto + serialization) is a distinct
  concern.
- **`INSTRUCTIONS.md` updated with Rule 8** — commit documentation convention,
  so this practice is codified for all contributors.

## Next step

Event storage and retrieval: a client sends `["REQ", <subscription_id>, <filter>]`
and the relay returns matching stored events. This forces us to persist accepted
events in memory.
