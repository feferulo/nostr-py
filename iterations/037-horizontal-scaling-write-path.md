# 037 — Horizontal scaling groundwork: write submitter, broadcaster, write queue

**Previous commit**: 23e6ef2

## What changed

Three new pieces, laying groundwork for running the relay as multiple
processes instead of one:

- `relay/broadcaster.py` (`RedisBroadcaster`): Redis pub/sub for
  cross-process event fanout — `publish(event)` / `subscribe()` returning
  an async iterator of plain dicts (Redis's message envelope is hidden
  behind the port).
- `relay/write_queue.py` (`WriteQueue`): a Redis list (`RPUSH`/`BLPOP`)
  request/reply queue — `submit(event)` (called by a connection-handling
  process) blocks until `receive()` + `reply()` (called by a writer
  process) produce a result.
- `relay/store_event.py` (`StoreEvent`) and a matching refactor of
  `relay/server.py`: `RelayServer` no longer decides accept/reject/store
  for a non-ephemeral `EVENT` itself — it calls an injectable
  `write_submitter.submit(event) -> {"ok", "reason", "stored"}` and uses
  the result. `StoreEvent` (the default) reproduces today's exact
  single-process storage decision, so this is a seam, not an observable
  behavior change, for the current single-process deployment.
  `WriteQueue.submit()` already satisfies the same shape, so it can be
  injected directly with no adapter class needed.

Also added: `redis` as a project dependency, a `redis` service in
`docker-compose.yml`.

## Why

The motivating question was "how would we eventually scale this
horizontally," which led through a design discussion (see below) to a
concrete conclusion: `EventStorage`'s `has()`-check-then-store logic
depends on being called by exactly one writer to stay race-free (the
same reason SQLite/LMDB allow only one writer transaction at a time), so
a multi-process deployment needs one process that owns storage and N
connection-handling processes that submit to it — rather than every
process keeping its own redundant, racy copy. This iteration builds the
two ports that split requires (`WriteQueue` for submission,
`Broadcaster` for fanout) and wires the first one into `RelayServer`.

## Decisions made

- **Redis for two separate mechanisms with different durability needs,
  not one.** Pub/sub (`Broadcaster`) is fire-and-forget — a missed live
  push is the same failure mode a single-process relay already has
  (client sees it on their next `REQ`). A list (`WriteQueue`) is
  durable — losing a submitted write because the writer briefly wasn't
  listening would be a real bug. Pub/sub doesn't queue messages for a
  disconnected subscriber; a Redis list does.

- **One writer, not parallelized writes.** Both SQLite (WAL) and LMDB
  allow exactly one writer transaction at a time; parallel writers to the
  same file would just serialize on that lock anyway. `strfry` (a
  well-regarded relay implementation) centralizes writes into one thread
  for this reason and parallelizes everything else instead — which lines
  up with what iterations 032 and 036 already found: SQLite query/write
  time was never our bottleneck, serialization and connection handling
  were.

- **`OK` sent only after storage is confirmed.** NIP-01 says `OK` means
  "accepted by the relay" (NIP-01.md:164) but is silent on what that
  means once "the relay" is a cluster — `strfry`'s README settles this
  for us by precedent: "The relay never returns `OK` until an event has
  been confirmed as committed to the DB." `submit()`'s blocking round
  trip makes this the natural behavior, not something requiring extra
  code.

- **Ephemeral events bypass the write submitter entirely.** They're never
  stored, so there's no accept/reject decision to defer, and no reason to
  pay a round trip through the single writer for something with no
  persistent state to serialize access to.

- **The submitter decides storage; `RelayServer` owns delivery.** Went
  through two versions of this. First version had the submitter call
  `_notify_subscribers` itself after a successful store — this worked,
  but only by accident: a real remote writer (consuming from
  `WriteQueue`) has no way to reach into some *other* process's
  locally-connected websockets, so that pattern couldn't have survived
  the jump to multi-process. Corrected so `submit()` returns a `stored`
  flag (distinct from `ok` — a duplicate is `ok: true`, `stored: false`)
  and `RelayServer` itself decides whether to notify. Caught via review
  before implementation, not via a failing test — worth noting since the
  first version's tests all still passed; they just didn't happen to
  exercise the multi-process constraint that made the design wrong.

- **`StoreEvent` (`relay/store_event.py`) stays a separate class from
  `EventStorage`, not merged into it.** Considered folding `submit()`
  directly onto `EventStorage`, with the idea that `EventStorage` would
  eventually also own the queue-consumption loop for a real multi-process
  `Writer`. Rejected on review: DECISIONS.md already documents "the
  server decides which [storage method] to call based on the
  classification" as deliberate — merging would reverse that, giving
  `EventStorage` a second reason to change (protocol policy) beyond its
  one today (persistence mechanics). The queue-loop half was the bigger
  problem: it would couple a class that's currently fast and
  Redis-free-to-test to async network I/O it has no inherent need for.
  "Always used together" (a `StoreEvent` is useless without an
  `EventStorage`) isn't the same test as "same reason to change" —
  `RelayServer` is also always paired 1:1 with an `EventStorage`, and
  nobody proposed merging those either. `StoreEvent` and `EventStorage`
  stay separate; a future `Writer` component should depend on both
  without either depending on the other.

- **Broadcaster is not wired into `RelayServer` yet.** Deliberately
  scoped out of this iteration — connecting it requires a background
  subscribe task and changes how ephemeral events get delivered
  cross-process, which is a big enough change to deserve its own
  iteration with its own tests, rather than growing this one further.

## Verification

- `uv run pytest` — 79/79 pass (72 existing + 7 new: 3 in
  `test_write_submitter.py` covering `RelayServer`'s delegation behavior
  via fakes, 4 in `test_store_event.py` unit-testing `StoreEvent`'s
  policy directly, no server/websockets involved; `test_broadcaster.py`
  and `test_write_queue.py` from earlier in this session run against the
  real `redis` container).
- Each new test written and confirmed to fail for the right reason
  (`ModuleNotFoundError`, `TypeError`, or a timeout demonstrating missing
  behavior) before implementing.
- Full regression suite re-run after each design iteration (the two
  `write_submitter` notify-ownership versions, then the
  `StoreEvent`-vs-`EventStorage` merge that was considered and rejected)
  — no existing test needed to change at any point.

## Next step

Wire `Broadcaster` into `RelayServer`: a persistent background task
subscribing to it and calling `_notify_subscribers` for received events,
plus routing ephemeral events through `publish()` instead of calling
`_notify_subscribers` directly. Then prove the writer/connection-handler
split works as two processes for real, before figuring out the actual
multi-process deployment entry point.
