# Architecture

A NIP-01 Nostr relay and client, structured as three packages with a
single data flow.

```
Client ──WebSocket──> RelayServer ──> EventStorage (SQLite)
                           |
                           v
                      Subscribers
```

## Packages

### `nostr/` -- shared protocol primitives

Event construction, SHA-256 id computation, Schnorr signing and
verification. No network, no storage -- pure data transformation.
Used by both the relay and the client.

### `relay/` -- relay server

Three modules with distinct responsibilities:

- **`event.py` -- policy layer.** Kind classification (`KindType` enum),
  event validation (structure, id, signature), filter validation, and
  `matches_filter` for real-time broadcast matching.

- **`storage.py` -- persistence layer.** SQLite with two tables:
  `events` (the full event) and `event_tags` (indexed single-letter tags,
  with `ON DELETE CASCADE`). Three storage paths by kind type:
  - `add` -- regular events, stored unconditionally.
  - `store_replaceable` -- keeps only the latest per pubkey+kind.
  - `store_addressable` -- keeps only the latest per pubkey+kind+d tag.

  All query filtering happens in SQL (`ids`, `authors`, `kinds`, `since`,
  `until`, `limit`, and `#<tag>` filters). Replaceable and addressable
  operations are atomic (single transaction).

- **`server.py` -- coordination layer.** WebSocket connection handling,
  message dispatch (EVENT, REQ, CLOSE), subscription tracking per
  connection. Calls the policy layer for validation, the persistence
  layer for storage, and `matches_filter` for real-time push to
  subscribers.

### `client/` -- async client

Thin WebSocket client. Publish events, subscribe with filters, receive
events via `asyncio.Queue`.

## Key design decisions

**Dual filtering paths.** Stored-event queries go through SQL in the
persistence layer. Real-time broadcast filtering uses `matches_filter`
in Python, since incoming events are already in memory and may not be
stored (ephemeral events). Both paths are exercised by the test suite
to catch divergence.

**Tag indexing.** NIP-01 requires single-letter tags to be indexed.
The `event_tags` table with an index on `(tag_name, tag_value)` serves
this role. Tag filters resolve via a SQL subquery. The JSON `tags`
column in `events` is retained for reconstructing full events on read.

**Policy vs mechanism.** `kind_type()` classifies the event (policy);
`EventStorage` provides storage methods (mechanism); the server decides
which to call. This keeps each module focused on one concern.

For the full list of non-obvious design choices and their reasoning,
see [DECISIONS.md](DECISIONS.md).
