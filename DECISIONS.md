# Architectural Decisions

A living summary of the non-obvious design choices in this project. Each
decision includes the reasoning so it can be revisited when circumstances
change. For the full history, see the individual iteration docs in `iterations/`.

## Project structure

- **Three packages: `nostr/`, `relay/`, `client/`.** Shared Nostr protocol
  primitives (event building, id computation, Schnorr crypto) live in
  `nostr/`. The relay and client are independent consumers. They are not
  nested under `nostr/` to keep them separable if packaging demands it
  later.

- **No `src/` layout.** The editable install via `uv` already prevents
  import ambiguity. Adding `src/` would require restructuring with no
  functional benefit.

- **Tests organized by package.** `tests/relay/` and `tests/client/`
  mirror the source packages. Relay tests use raw WebSocket messages, not
  client code, to keep them independent.

- **Single README at the root.** The three packages are one project, not
  independent libraries.

## Cryptography

- **`coincurve` as a runtime dependency.** Both the relay (signature
  verification) and client (event signing) need secp256k1 Schnorr support.

- **C FFI for Schnorr verification.** `coincurve.PublicKey.verify()` only
  supports ECDSA. We use `secp256k1_schnorrsig_verify` from
  `coincurve._libsecp256k1` directly. This is an internal API — if
  `coincurve` exposes Schnorr natively in a future version, we should
  switch.

## Storage

- **SQLite via `EventStorage`.** Events are stored in a SQLite database
  (`relay/storage.py`). The server accepts a `db_path` parameter
  (defaults to `:memory:` for tests). WAL mode is enabled for concurrent
  read performance.

- **Query filtering entirely in SQL; broadcast filtering in Python.**
  `EventStorage.query()` builds SQL WHERE clauses for all NIP-01 filter
  fields including tag filters. Real-time broadcast
  (`_notify_subscribers`) uses `matches_filter` in Python, since those
  events are already in memory and haven't been stored yet. The two
  filtering paths must produce identical results; the existing test suite
  exercises both paths (stored queries and real-time push) and will catch
  divergence.

- **`event_tags` table for tag indexing.** Single-letter tags are
  extracted on insert into a separate table with an index on
  `(tag_name, tag_value)`. NIP-01 specifies that "all single-letter key
  tags are expected to be indexed by relays." Tag filters use a
  subquery against this table. The JSON `tags` column is kept for
  reconstructing the full event on read. Foreign key with `ON DELETE
  CASCADE` ensures tag rows are cleaned up automatically when an event
  is deleted.

- **Indexes are added only where NIP-01 requires them.** `pubkey`,
  `kind`, and `created_at` have no indexes, so `authors`, `kinds`, and
  `since`/`until` filters do a full `SCAN events` (confirmed via
  `EXPLAIN QUERY PLAN`). NIP-01 says nothing about indexing these
  fields — only single-letter tags. Rather than quietly adding
  performance indexes the spec doesn't call for, this is left as-is and
  measured: stress testing (iteration 035) treats the unindexed
  `authors` path's performance as a real characteristic of a
  spec-minimal relay, not a bug to patch.

- **`EventReader` protocol (`relay/storage.py`) narrows what
  `RelayServer` can do with storage for reads.** `RelayServer` only ever
  calls `.query()` on its own storage reference (writes go through
  `write_submitter`), so that reference is typed as `EventReader` — a
  `typing.Protocol` exposing only `query()` — rather than the full
  `EventStorage`. `EventStorage` needs no changes to satisfy it (Python
  Protocols are structural, not nominal). This makes the "writes only
  through write_submitter" invariant checkable by `mypy`/`pyright`
  instead of only enforced by discipline — see "Static type checking"
  under Infrastructure for how that check gets run.

- **`WriteSubmitter` protocol (`relay/store_event.py`) types the
  `write_submitter` injection point.** Declares just
  `async def submit(self, event: dict) -> dict`. `StoreEvent`,
  `WriteQueue`, and test fakes all satisfy it structurally with no shared
  base class — `WriteQueue.submit()`'s extra `timeout` parameter is fine
  since it has a default. Verified both that a correct fake type-checks
  cleanly and that a wrong one (non-async, wrong return type) is rejected
  with a clear error naming the mismatch. Before this, `write_submitter`
  had no type annotation at all, so mypy checked nothing about how it was
  used or what satisfied it — the same "documented in prose, not checked"
  gap `EventReader` closed for reads, now closed for writes too.

- **Query and submit stay two separately-injectable concerns, not one
  combined interface.** Considered bundling `query()` and `submit()`
  into a single object `RelayServer` would hold one reference to.
  Rejected: `WriteQueue` (the multi-process write adapter) has no
  storage connection and no sensible way to implement `query()`, so a
  combined interface would force either a meaningless stub method on it
  or routing reads through the single writer — the exact bottleneck
  iteration 037 specifically avoided by keeping reads local (safe under
  SQLite's WAL mode, which supports many concurrent readers alongside
  one writer, even across separate OS processes). It would also make
  test fakes worse: `FakeWriteSubmitter` (used in `test_write_submitter.py`)
  only implements `submit()` today because that's all those tests need;
  a combined interface would force every write-focused fake to also
  stub out an irrelevant `query()`.

## Event kind policies

- **`KindType` enum and `kind_type()` live in `relay/event.py`.**
  Kind classification drives relay storage policy, not shared protocol
  behavior. The client has no reason to classify kinds.

- **Policy vs mechanism separation.** `kind_type()` classifies the
  event (policy); `EventStorage` provides `add`, `store_replaceable`,
  and `store_addressable` methods (mechanism). The server decides which
  to call based on the classification.

- **Undefined kinds are rejected.** Kinds outside all NIP-01 defined
  ranges get `["OK", id, false, "invalid: unsupported event kind"]`.
  Stricter than required but makes behavior explicit.

- **Ephemeral events are broadcast but not stored.** No storage method
  exists for them — the server skips the storage call entirely.

- **Addressable event lookup via `event_tags`.** `store_addressable`
  queries the `event_tags` table for the `d` tag instead of a dedicated
  column. Events with no `d` tag use a `NOT EXISTS` subquery. This
  eliminated the redundant `d_tag` column from the `events` table.

## Event handling

- **Duplicate events return `["OK", id, true, "duplicate: ..."]`.** The
  relay accepted the event (it already has it) — not an error. Duplicates
  are not re-stored and not re-broadcast to subscribers.

- **`_notify_subscribers` iterates all connections.** O(connections ×
  subscriptions) per event. Fine for the current scale; if stress tests
  reveal this as a bottleneck, we'll index by filter criteria.

- **Non-ephemeral EVENT handling goes through an injectable
  `write_submitter` port, not direct storage calls.** `RelayServer` no
  longer decides accept/reject/store for itself — it calls
  `write_submitter.submit(event) -> {"ok", "reason", "stored"}` and uses
  `ok`/`reason` verbatim for the `OK` response. This is preparation for
  horizontal scaling: a future multi-process deployment can inject a
  Redis-backed `WriteQueue` (already built and tested in
  `relay/write_queue.py`) so a single writer process owns storage while N
  connection-handling processes submit to it, instead of every process
  racing to write the same event to shared storage.

- **`StoreEvent` (`relay/store_event.py`) is the canonical NIP-01 write
  policy, not merely "the local-mode adapter."** It's the default
  injected into `RelayServer`, reproducing today's exact single-process
  storage behavior (so this whole port is a seam, not an observable
  behavior change, for the single-process case) — but it's meant to be
  reused, not reimplemented, when a real multi-process `Writer` gets
  built later: that `Writer` should wrap this same `StoreEvent` instance
  and expose it over `WriteQueue`, rather than duplicating its
  has()-check/kind-dispatch/decide-`ok`-`reason` logic against the queue
  directly. Keeping this logic in one place, reused via two different
  transports (direct call vs. queue), avoids two independent
  implementations of "what NIP-01 says to do with a kind" quietly
  drifting apart over time. `StoreEvent` is tested directly and in
  isolation from `RelayServer`/websockets in `tests/relay/test_store_event.py`
  — `RelayServer`'s own tests (`tests/relay/test_write_submitter.py`)
  only cover its delegation behavior (using the injected result,
  notifying on `stored`, bypassing the submitter for ephemeral events),
  using fakes rather than re-verifying `StoreEvent`'s policy.

- **The write submitter only decides storage; `RelayServer` owns
  delivery.** `submit()`'s `stored` field (distinct from `ok` — a
  duplicate is `ok: true` but `stored: false`) tells `RelayServer`
  whether to call `_notify_subscribers`; the submitter itself never
  touches subscriptions. This was a correction from an earlier version
  where `StoreEvent` called notify directly — that only worked by
  accident in-process, since a real remote writer (consuming from
  `WriteQueue`) has no way to reach into some *other* process's
  locally-connected websockets. Keeping the submitter's contract to "just
  the storage decision" means the same logic holds regardless of which
  implementation is injected.

- **`OK` is only sent after storage is confirmed, not right after
  validation.** NIP-01 only says `OK` means "accepted by the relay"
  (NIP-01.md:164) and doesn't define what that means once "the relay" is
  a cluster of processes — it's silent, not prescriptive, here. `strfry`
  (a well-regarded relay implementation) resolves this the same way:
  "The relay never returns `OK` until an event has been confirmed as
  committed to the DB." `submit()`'s blocking round trip (whether the
  local, synchronous implementation or a future `WriteQueue`-mediated
  one) is what makes this the natural behavior rather than something
  requiring extra code to enforce.

- **Ephemeral events bypass the write submitter entirely.** They're never
  stored per NIP-01, so there's no accept/reject storage decision to
  defer — routing them through the submitter would mean an unnecessary
  `has()` check (always `False`, since nothing ever stores one to find)
  and, in the multi-process case, a pointless round trip through the
  single writer for something with no persistent state to serialize
  access to.

- **`Broadcaster` wired into `RelayServer`: both publish call sites
  (ephemeral events, and stored non-ephemeral events) call
  `self._broadcaster.publish(event)` instead of `_notify_subscribers`
  directly.** `RelayServer.run()` starts one background task
  (`_consume_broadcaster`) that subscribes once and calls
  `_notify_subscribers` for every event it receives, cancelled
  alongside the websocket server in `run()`'s `finally`. Defaults to
  `LocalBroadcaster`, so this is a seam, not an observable behavior
  change, for single-process use — verified by re-running the full
  suite with `-W error::RuntimeWarning` (no dangling-task warnings from
  the new background task's cancellation) and by an end-to-end check
  against a real `RedisBroadcaster` (not just `LocalBroadcaster` or
  mypy's structural check).

- **`LocalBroadcaster` (`relay/broadcaster.py`) satisfies the exact same
  `publish`/`subscribe` shape as `RedisBroadcaster`, backed by an
  `asyncio.Queue`, rather than a synchronous shortcut that calls
  `_notify_subscribers` directly.** An earlier version of this design
  had `RelayServer` special-case whether to spawn the background
  subscribe task based on which concrete broadcaster was injected —
  rejected on review, since that means `RelayServer` would need to know
  the concrete type of a supposedly swappable port, defeating the point
  of it being one. Giving `LocalBroadcaster` a real (if trivial)
  `subscribe()` means `RelayServer` always runs the same one
  background task, unconditionally, regardless of which broadcaster is
  injected — the only difference between single-process and
  multi-process is which adapter gets constructed. Cost: delivery goes
  from fully synchronous (today) to asynchronous-but-effectively-
  immediate (one event-loop tick via the queue) even in the default
  case — small enough that no existing test needed to change.

- **`Broadcaster` protocol added (`relay/broadcaster.py`), same pattern
  as `EventReader`/`WriteSubmitter`.** Declares `publish(event) -> None`
  and `subscribe() -> AsyncIterator[dict]`. `LocalBroadcaster`,
  `RedisBroadcaster`, and test fakes all satisfy it structurally.

## Multi-process deployment

- **`Writer` (`relay/writer.py`) wraps `StoreEvent`, doesn't reimplement
  it.** Loops `WriteQueue.receive()` → `write_submitter.submit()` →
  `WriteQueue.reply()`. This is exactly the reuse iteration 037 called
  for when it first described the intended shape of a multi-process
  `Writer` — confirmed workable once actually built, not just planned.
  `Writer` itself doesn't call the `Broadcaster` — the connection
  handler that originally submitted the event does that (via
  `RelayServer`'s existing `if result["stored"]: publish()`, unchanged
  regardless of whether `write_submitter` is `StoreEvent` or
  `WriteQueue`), since it already holds the reply and its own
  broadcaster reference; there's no reason for `Writer` to also need one.

- **`Writer`'s `--db` must be a real file path, not `:memory:`, and this
  is enforced with a clear error rather than left to silently
  misbehave.** `:memory:` databases exist only within the connection
  that created them — a distributed writer using one would be invisible
  to every connection-handling process. Unlike most validation in this
  project (added only when a test demands it), this check exists because
  the failure mode without it is silent and confusing (the writer would
  appear to work, storing nothing anyone else could see) rather than a
  test gap.

- **`relay/__main__.py`'s `--redis-url` flag is the only thing that
  switches a `RelayServer` from single-process to multi-process mode.**
  When set, it constructs `WriteQueue`/`RedisBroadcaster` instead of
  leaving `write_submitter`/`broadcaster` at their local defaults — no
  other code path changes. `--metrics-port` was added alongside it,
  since running more than one relay instance on one host (needed to
  prove fanout across processes) means each needs its own Prometheus
  port, not just its own websocket port.

- **Found and fixed via the real multi-process proof, not a unit test:
  `WriteQueue`'s Redis client has its own independent socket-level read
  timeout (5s, `redis`'s `DEFAULT_SOCKET_TIMEOUT`), separate from the
  Redis *protocol*-level `BLPOP timeout=0` ("block forever") we
  explicitly pass in `receive()`.** A standalone `Writer` process with
  nothing submitted for 5+ seconds hit a client-side `TimeoutError` and
  crashed, despite `timeout=0` meaning "never time out" at the Redis
  level. Every existing automated test submitted something within
  milliseconds, so this never surfaced there — only running the Writer
  as a genuinely idle, separate process caught it. Fixed by passing
  `socket_timeout=None` when constructing the Redis client, so the only
  timeout that governs blocking calls is the one we explicitly pass per
  call.

- **A second, related timeout bug found only under real heavy
  concurrent load: `socket_connect_timeout` (also 5s by default),
  separate again from `socket_timeout`.** Running the combined stress
  sweep against 4 real connection-handler processes all submitting
  through the same `WriteQueue`/Redis at once produced client-side
  `redis.exceptions.TimeoutError: Timeout connecting to server` errors
  under the highest concurrency level — establishing a new pooled Redis
  connection occasionally took longer than 5s under contention, not
  because Redis was unreachable. Fixed the same way, in both
  `WriteQueue` and (proactively, since it shares the same client
  defaults and hadn't yet been exercised this hard) `RedisBroadcaster`:
  `socket_connect_timeout=None`. Neither of the two `WriteQueue` timeout
  bugs was reachable by any test lighter than genuinely heavy,
  multi-process concurrent load — the whole reason to keep insisting on
  real proofs rather than trusting unit tests alone for this kind of
  thing.

- **`nginx` added as a load balancer (`loadbalancer/nginx.conf`,
  a new `docker-compose.yml` service) so every stress script and client
  can keep pointing at one default URL (`ws://localhost:9700`)
  regardless of whether one relay or several connection-handler
  processes are behind it.** Before this, testing the distributed
  deployment meant manually tracking multiple ports and (for
  `combined_stress.py`) passing multiple `--url` values to round-robin
  across in the client itself — workable for a one-off proof, but
  awkward for routine iteration. nginx's default round-robin upstream
  balancing does the same job transparently.

- **Only `nginx` is containerized; the Writer and connection-handler
  processes stay on the host, extending the iteration 033 decision
  rather than reversing it for convenience.** Considered dockerizing all
  of it for a single `docker compose up` workflow. Rejected: this
  project's central purpose is measuring Python's real performance
  characteristics under load — putting the actual measured components
  behind Docker's network virtualization would add an unknown, variable
  cost to every future stress-test comparison, undermining exactly the
  kind of careful isolation this session's other findings depended on
  (the two Redis timeout bugs above were only findable because nothing
  about the test setup was already an unknown quantity). nginx's own
  overhead isn't the same kind of confound — it's new infrastructure
  being added deliberately, and a real deployment would pay the same
  cost, so it doesn't distort the comparison.

- **`relay/__main__.py` gained a `--host` flag (default `localhost`,
  preserving existing behavior).** Needed because nginx — running in
  its own container — reaches connection-handler processes via
  `host.docker.internal`, which requires the process to be listening on
  `0.0.0.0`, not just the loopback interface. `scripts/start_distributed.py`
  passes `--host 0.0.0.0` explicitly for the handlers it starts; nothing
  else changes its binding behavior.

- **`scripts/start_distributed.py` handles `SIGTERM` explicitly, not just
  `KeyboardInterrupt`.** Found by actually killing the script with plain
  `kill <pid>` and checking `ps` afterward: Python only raises
  `KeyboardInterrupt` for `SIGINT` (Ctrl+C), so `SIGTERM` bypassed the
  `try/finally` cleanup entirely and orphaned every child process (the
  Writer and all N handlers) — the exact failure mode this script exists
  to avoid. Fixed by installing a `SIGTERM` handler that raises
  `KeyboardInterrupt`, routing both signals through the same cleanup
  path.

- **`monitoring/prometheus.yml` scrapes all five possible metrics
  ports at once (`:9701` single-process default, `:9801`/`:9803`/
  `:9805`/`:9807` the four `scripts/start_distributed.py` handlers)
  under one job, rather than switching config based on deployment
  mode.** Whichever aren't actually running just show as `down` targets
  in Prometheus — harmless, and means the same `docker compose up -d`
  works unmodified for either a single-process or distributed relay,
  with no config toggle to remember. This was a real, initially-missed
  gap: the dashboard (from iteration 033) was built and wired only for
  the single-process case, and would have silently shown nothing for a
  distributed deployment without this.

- **Grafana panel queries wrap throughput in `sum(...)` and latency in
  `histogram_quantile(q, sum(rate(...)) by (le))` rather than bare
  `rate()`/`histogram_quantile()`.** `sum()` before `histogram_quantile`
  merges each instance's bucket counts before computing the percentile —
  the statistically valid way to get one aggregate percentile across
  multiple relay instances, unlike averaging separately-computed
  per-instance percentiles (which is not a valid operation on
  percentiles). With one instance scraped (the single-process case),
  `sum()` over one series is a no-op, so the same panels work unchanged
  in both deployment modes.

## Subscriptions

- **Tracked per connection as `{websocket: {sub_id: filters}}`.** Simple
  dict-of-dicts. Cleaned up via `try/finally` when the connection closes.

- **REQ with an existing sub_id replaces the subscription.** Dict
  assignment naturally overwrites. NIP-01 describes sub_id as identifying
  "a subscription per connection."

- **CLOSE silently ignores unknown sub_ids.** `dict.pop` with a default.
  NIP-01 doesn't specify error behavior for this case.

- **`_notify_subscribers` catches `websockets.exceptions.ConnectionClosed`
  around each individual `send()`, not just around the per-connection
  message loop in `_handle_connection`.** It runs inside
  `_consume_broadcaster`, a single background task shared by every
  connection. A subscriber whose socket died abruptly (client crash,
  network loss) can still have a live entry in `_subscriptions` in the
  window before its own handler task notices and runs `finally: del
  self._subscriptions[websocket]` — `ws.send()` on it raises immediately.
  Left uncaught, that one dead connection would propagate up through the
  shared task and kill it, silently ending real-time fanout for every
  other subscriber, not just the one that disconnected. Caught broadly
  (`ConnectionClosed`, not just `...Error`) rather than mirroring
  `_handle_connection`'s narrower catch: here the failure is a direct
  `send()` call, not an `async for` loop that naturally ends on a clean
  close, so both a stale clean-closed and a stale abruptly-closed entry
  need the same handling.

- **`_notify_subscribers` also removes a connection from `_subscriptions`
  once its `send()` raises `ConnectionClosed`, rather than only catching
  and moving on.** Otherwise the same dead entry gets retried — and
  logged — on every future published event until the per-connection
  handler's own independent (recv-side) cleanup eventually catches up.
  Deletion is deferred until after the `for ws, subs in
  self._subscriptions.items()` loop finishes (collected into a `stale`
  set during iteration, deleted afterward): removing a key from a dict
  while iterating it directly raises `RuntimeError: dictionary changed
  size during iteration`.

- **Fanout serializes the event body once per published event, reused
  across all matching subscribers.** `_notify_subscribers` computes
  `json.dumps(event)` once, then builds each subscriber's frame as
  `f'["EVENT", {json.dumps(sub_id)}, {event_json}]'` rather than calling
  `json.dumps(["EVENT", sub_id, event])` per subscriber (which re-encodes
  the whole event every time). Profiling (iteration 043) showed the
  outbound send path — not crypto — dominated event-loop CPU; the
  redundant per-subscriber re-encoding scales with subscriber count and
  runs on the single shared broadcaster task, so it blocked all
  connections. A micro-benchmark measured ~6× faster serialization at 24
  subscribers/event, ~9× at 256. The f-string reproduces the old
  `json.dumps` output byte-for-byte (default `", "` separators),
  including JSON-escaped `sub_id`s — `sub_id` is passed through
  `json.dumps` (not raw-interpolated) precisely because it is arbitrary
  client text validated only for length, so it may contain characters
  needing escaping. Behavior-neutral: a refactor guarded by the existing
  broadcast tests plus a two-subscriber fanout test, not a red→green
  change.

## Filter matching

- **`limit` is applied per filter, not globally.** Each filter in a REQ
  independently selects its top-N events. Results are deduplicated across
  filters before sending. NIP-01 is ambiguous on this — we chose the
  common relay interpretation.

- **Sort key for limit: `(-created_at, id)`.** Descending time, ascending
  lexical id for tiebreaks. Matches the spec: "the event with the lowest
  id (first in lexical order) should be first."

- **Tag filters match only `tag[1]`.** NIP-01 tags are arrays where the
  first element is the name and subsequent elements are values. We match
  against the primary value. If a future NIP requires matching additional
  positions, a test will drive it.

- **`since` is `>=`, `until` is `<=`.** Per NIP-01: "since <= created_at
  <= until holds."

## Validation and error handling

- **`ValidationError` exception pattern.** Both `validate_event` and
  `validate_filter` raise `ValidationError` instead of returning error
  strings. The server uses a single try/except block per message type,
  which scales cleanly as more validation steps are added.

- **CLOSED message for invalid REQs.** Subscription IDs are validated
  (non-empty, max 64 chars) and hex filter fields (`ids`, `authors`,
  `#e`, `#p`) must be exact 64-char lowercase hex. Invalid REQs
  receive `["CLOSED", sub_id, "invalid: ..."]` per NIP-01.

- **Event structural validation.** All 7 required fields (`id`, `pubkey`,
  `created_at`, `kind`, `tags`, `content`, `sig`) are checked before
  processing. Missing fields get `["OK", id, false, "invalid: ..."]`.

- **Missing `id` gets NOTICE, not OK.** The OK response format requires
  the event id. If `id` is absent, the server cannot form a valid OK,
  so it sends a NOTICE instead. The `id` check lives in the server
  (which needs it for response formatting), not in `validate_event`
  (which only raises `ValidationError`).

- **Message array bounds checking.** All messages must be JSON arrays
  with at least 2 elements. REQ requires at least 3 (type, sub_id,
  filter). Malformed messages get a NOTICE, not a crash.

- **NOTICE for malformed input.** Invalid JSON, unknown message types,
  events missing `id`, and structurally invalid messages get a
  `["NOTICE", "error: ..."]` response. The connection survives — no
  disconnection for bad messages.

- **NOTICE uses `error:` prefix.** NIP-01 doesn't define NOTICE prefixes,
  but this is consistent with the machine-readable prefix convention in OK
  messages.

## Client

- **Random key if none provided.** `PrivateKey()` generates a random key.
  Keeps the simple case simple while allowing key injection.

- **Per-subscription `asyncio.Queue`s for event buffering.** A shared
  queue of bare events (or even of `(sub_id, event)` tuples with a
  filter) cannot cleanly support concurrent REQs: `asyncio.Queue` has
  no peek, so filtering forces re-queueing and reorders relative to
  later arrivals. One queue per `sub_id` makes `next_event(sub_id)` a
  natural demux. Re-subscribing the same `sub_id` replaces its queue
  (mirrors REQ replace on the relay).

- **Single background `_read_loop` owns `ws.recv()`.** Concurrent
  `subscribe()` / `next_event()` must not each call `recv()`: websockets
  raises `ConcurrencyError` if two recv coroutines overlap, and a
  drain loop that only keeps matching EOSE silently drops another
  subscription's EOSE (relays need not resend it). The reader demuxes
  EVENT → per-sub queue, EOSE → per-sub `asyncio.Event`, OK →
  per-event-id Future for `publish`. Started in `__aenter__`, cancelled
  in `__aexit__`.

- **OK waiters keyed by event id, not a shared queue.** NIP-01 OK
  echoes the event id. A single `_ok_queue` lets concurrent `publish()`
  calls steal each other's OK. Register a Future before `send(EVENT)`,
  resolve it from the reader by `message[1]`.

- **`next_event` requires `sub_id`.** Returning a bare event is enough
  once the caller names the subscription; a `(sub_id, event)` return
  type would only be needed for an "any subscription" waiter, which no
  test demands. Breaking change from the previous no-arg API.

- **`close()` still does not drop the local queue.** Dropping it would
  make post-CLOSE `next_event(sub_id)` unable to observe a relay that
  wrongly kept pushing — the existing unsubscribe test relies on that
  timeout. Leftover pre-CLOSE buffered events remain readable.

## Testing

- **`conftest.py` fixtures for relay tests.** `relay_server` provides a
  single server instance; `make_relay_server` creates multiple instances
  sharing the same `db_path` (used by the persistence test). Centralizes
  server construction so changes propagate to one place. `storage` (a
  fresh in-memory `EventStorage`) and `store_event` (a `StoreEvent`
  wrapping it) follow the same pattern for tests that unit-test the write
  policy directly, without a server or websockets.

## Infrastructure

- **`uv` for all dependency management.** No bare `pip install`. Runtime
  and dev dependencies tracked in `pyproject.toml` with `uv.lock` committed.

- **Static type checking with `mypy`, enforced via a version-controlled
  but per-clone-activated pre-commit hook.** The codebase already had
  type hints throughout before this; `mypy` (added as a dev dependency)
  makes them checked rather than purely documentary — this is what gives
  the `EventReader` protocol (see Storage) real teeth, since without a
  checker running, a narrower type is just a comment nobody's forced to
  respect. The hook lives at `.githooks/pre-commit` (tracked in git) but
  git doesn't activate hooks from repo content automatically — each
  clone needs `git config core.hooksPath .githooks` once (documented in
  README.md's Setup section). `--no-verify` bypasses it; that's git's
  standard escape hatch, not something this project tries to prevent.

- **Relay entry point: `uv run python -m relay`.** Accepts `--port`
  (default 9700) and `--db` (default `:memory:`) via argparse.

- **WebSocket per-message compression is disabled (`compression=None` in
  `websockets.serve`).** websockets enables permessage-deflate by
  default. The relay's hot path is serializing and writing many small
  JSON frames on the event loop; profiling under load (iteration 043)
  attributed ~12% of on-CPU event-loop time to zlib in the send path, for
  bandwidth savings that don't matter on a localhost/LAN relay. Since the
  loop is single-threaded and CPU-bound under concurrency, that
  compression time directly blocks every connection, so turning it off
  reclaims loop capacity rather than just trading CPU for bandwidth.

- **Prometheus metrics on port 9701.** `prometheus_client`'s built-in
  HTTP server runs alongside the relay. Metrics live in
  `relay/metrics.py`. See [METRICS.md](METRICS.md) for the full list.

- **Each metric is scoped to one layer.** `relay_event_processing_seconds`
  times the full EVENT path in the server; `relay_query_seconds` times only
  `storage.query()` inside the REQ path. Scoping each metric to a single
  layer makes it possible to distinguish server-side overhead from storage
  latency without guessing at boundaries. Invalid REQs (rejected before
  reaching storage) are not observed by `relay_query_seconds`.

- **`relay_req_seconds` added alongside `relay_query_seconds`, not instead
  of it.** `relay_query_seconds` alone made the DB query look fast without
  showing why clients still saw much higher latency — that gap was only
  visible by comparing against a stress script's own client-side numbers,
  outside Prometheus entirely. `relay_req_seconds` times the full REQ path
  (receipt to EOSE, i.e. validation + query + sending every matched event),
  so plotting both on one Grafana panel makes the query-vs-send split
  visible directly, without needing to cross-reference external tooling.

- **`py-spy` for profiling, not runtime instrumentation.** Added as a dev
  dependency so stress runs can be profiled without modifying application
  code. It is never imported by the relay itself.

- **Manual integration testing with `nak`.** Automated `nak` tests would
  add complexity without a test demanding it. Port 9700 by convention.

- **Iteration documentation in `iterations/`.** Each well-rounded iteration
  gets a doc file (named after the commit message) that ships as part of
  the commit. It references the previous commit hash for traceability.

- **Prometheus + Grafana via `docker-compose.yml`, relay stays on the
  host.** The relay isn't containerized — only the monitoring stack is.
  Prometheus reaches the host-run relay through
  `host.docker.internal:9701` (via `extra_hosts: host-gateway`, required
  on Linux where that hostname isn't defined by default).

- **Grafana's Prometheus datasource is auto-provisioned, with a pinned
  `uid: prometheus`.** A datasource config under
  `monitoring/grafana/provisioning/datasources/` is mounted into the
  container so the Prometheus datasource exists on first boot, with no
  manual UI setup after `docker compose up`. The uid is pinned rather
  than left to auto-generate because a provisioned dashboard
  (`monitoring/grafana/provisioning/dashboards/`) references it by uid;
  a random uid broke on container recreation ("data source not found").

- **`combined_stress.py` runs writers, readers, and subscribers
  concurrently** to surface event-loop contention that isolated
  write/read scripts can't. Two conventions from it are worth keeping in
  mind for future stress tooling: (1) event pools for long-running
  workers must be unique and non-recycled, or the relay's duplicate
  short-circuit silently turns a write-throughput measurement into a
  duplicate-detection one; (2) any filter with an unbounded initial
  snapshot (e.g. `{"kinds": [1]}`) must be scoped with `since` pinned to
  run start, or its initial REQ will replay the relay's entire
  accumulated test history and starve everything else on the event loop.

- **Redis added for horizontal scaling, via two separate mechanisms with
  different durability needs — not one.** `relay/broadcaster.py`
  (`RedisBroadcaster`) is Redis pub/sub for cross-process fanout:
  fire-and-forget is fine there, since a subscriber missing a live push
  is the same failure mode a single-process relay already has (they'd
  just see it on their next `REQ`). `relay/write_queue.py` (`WriteQueue`)
  is a Redis list (`RPUSH`/`BLPOP`), not pub/sub, for routing validated
  events from connection-handling processes to the single writer process
  that owns storage: losing a submitted write because pub/sub doesn't
  queue messages for a disconnected consumer would be a real correctness
  bug, not a cosmetic one. A list also guarantees exactly one consumer
  gets each item (a pop removes it) and FIFO ordering — both required for
  a single writer processing submissions safely.

- **A single writer process owns storage; write-throughput is
  deliberately not parallelized.** Both SQLite (WAL mode) and LMDB (used
  by the `strfry` relay implementation) allow exactly one writer
  transaction at a time — multiple processes attempting concurrent writes
  to the same file would just serialize on that lock anyway, with only
  contention overhead to show for it. `strfry`'s architecture centralizes
  writes into one thread for this exact reason, and parallelizes what
  actually benefits from it instead (signature verification, connection
  I/O, subscription fanout matching) — our own stress testing (iterations
  032, 036) found the same thing: SQLite query/write time was never the
  bottleneck, serialization and connection handling were. `WriteQueue`
  exists to let N connection-handling processes submit to that one writer
  rather than each maintaining its own redundant, racy copy of storage.

- **`relay/__main__.py`'s default logging level is `WARNING`, not
  `INFO`.** At `INFO`, the `websockets` library itself logs a line for
  every connection open/close — harmless normally, but noisy enough
  during stress tests (hundreds of short-lived connections) that it
  drowned out the relay's own output. `WARNING` still surfaces real
  problems (`logger.exception` for connection errors is `ERROR`, always
  shown); `--debug` still switches to `DEBUG` for anyone who wants the
  verbose path.

- **Stress scripts use `logging` for diagnostics and plain `print()` for
  the actual output (results tables, summaries) — not one or the
  other.** `combined_stress.py`'s progress messages ("Seeding N
  events...", "Running for Xs...", the writer-pool-exhaustion warning)
  go through a module-level `logger` (configured to `INFO`, stderr by
  default); the sweep table and `print_result()` output stay as
  `print()`. Using `logging` for everything doesn't work cleanly here:
  its default handler already writes to stderr, so the table would
  either have to go through a separately-configured stdout handler (more
  setup for no behavior change) or logging would have needed fighting to
  suppress its default timestamp/level prefix, which would visually
  break the table's fixed-width columns. Using `print()` for everything
  was the previous state, and required manually passing `file=sys.stderr`
  at every diagnostic call site to keep the table separable via shell
  redirection — `logging` gets the same separation for free, plus
  levels, without per-call bookkeeping.
