# 040 — Writer process, and proof of the multi-process split

**Previous commit**: 4d08285

## What changed

- Added `Writer` (`relay/writer.py`): loops `WriteQueue.receive()` →
  `write_submitter.submit()` → `WriteQueue.reply()`. Runnable as
  `python -m relay.writer --db <path> [--redis-url ...]`. Rejects
  `--db :memory:` with a clear error rather than silently misbehaving.
- Extended `relay/__main__.py` with `--redis-url` (switches a
  `RelayServer` from local defaults to `WriteQueue`/`RedisBroadcaster` —
  the only thing that turns it into a "connection handler" for a
  multi-process deployment) and `--metrics-port` (so more than one
  instance can run on one host without a Prometheus port collision).
- Fixed a real bug in `WriteQueue` found while proving this: passed
  `socket_timeout=None` to the Redis client constructor, since its
  independent 5-second client-side socket read timeout was killing
  `receive()`'s connection whenever nothing was submitted for 5+ real
  seconds — unrelated to the `timeout=0` ("block forever") we already
  pass at the Redis *protocol* level via `BLPOP`.
- Two new automated tests (`tests/relay/test_writer.py`), and a
  reusable orchestration script (`scripts/verify_multiprocess.py`) that
  launches the Writer and two connection-handler processes as real
  subprocesses, runs the cross-process checks, and tears everything
  down — a single `uv run python scripts/verify_multiprocess.py` rather
  than manually juggling three background processes each time.

## Why

Iterations 037-039 built and wired both ports (`write_submitter`,
`broadcaster`) but only ever exercised them within one process's test
suite — real duck-typed objects, real Redis, but one Python interpreter,
one event loop, one GIL. That doesn't prove the actual thing this whole
effort was for: that independent OS processes, with no shared memory,
correctly coordinate through SQLite's WAL mode (for reads) and Redis
(for writes and fanout). This iteration builds the one missing piece
(`Writer`) and proves the full split for real.

## Decisions made

- **`Writer` doesn't call `Broadcaster`.** The connection-handling
  process that originally received the client's `EVENT` and submitted
  it already holds the reply and its own broadcaster reference —
  `RelayServer`'s existing `if result["stored"]: publish()` logic
  doesn't care whether `write_submitter` was `StoreEvent` or
  `WriteQueue`, so it already does the right thing unchanged. Giving
  `Writer` its own broadcaster reference too would be duplicating a
  decision that's already made correctly elsewhere.

- **`--db :memory:` is rejected for `Writer` with an explicit error.**
  The one piece of validation added specifically for this component,
  against this project's usual "don't validate what a test doesn't
  demand" — justified because the failure mode without it is silent
  (the writer runs, appears fine, stores nothing anyone else can see)
  rather than an obvious crash.

- **The subprocess-level proof is a standalone script
  (`scripts/verify_multiprocess.py`), not a pytest test.** Consistent
  with this project's existing precedent for `nak` ("automated tests
  would add complexity without a test demanding it") — spawning real
  subprocesses, coordinating shutdown, and cleaning up shared state adds
  real test-infrastructure weight for a scenario `test_writer.py`
  already covers at the logic level (two asyncio tasks, real Redis, one
  process). It's still committed and rerunnable on demand (mirroring
  `stress/`'s scripts, which aren't part of the pytest suite either) —
  the point is keeping it out of the automated suite's runtime and
  Redis/subprocess-orchestration dependency, not making it a one-off.
  It exists to catch exactly the class of bug that *can't* show up in a
  same-process test — and it did (see below).

## Verification

- `uv run pytest tests/relay/test_writer.py` — 2/2 pass: a `Writer`
  looping in the background correctly processes a submitted event
  (stores it, replies) and correctly reports a duplicate on resubmission.
- `uv run pytest -q` — 87/87 pass (85 existing + 2 new).
- `uv run mypy relay/` — clean.
- **Real three-process proof** (`uv run python scripts/verify_multiprocess.py`,
  run twice to confirm repeatability and clean teardown — no orphaned
  processes either time, confirmed via `ps`): launches a `Writer`
  process and two independent `RelayServer` connection-handler
  processes (`--port 9800` and `--port 9802`), all separate
  `uv run python -m ...` invocations, sharing one SQLite file (in a
  fresh `tempfile.TemporaryDirectory()` per run) and the real `redis`
  container — no shared Python memory at all. It then:
  1. Published an event via handler A; queried it via handler B by
     `id` and got it back — proving handler B's own independent SQLite
     connection sees what the Writer (a third, separate process)
     persisted, via WAL, not via any direct communication between the
     two handlers.
  2. Opened a live subscription on handler B, published a *new* event
     via handler A, and confirmed handler B's subscriber received it as
     an unsolicited real-time push — proving `RedisBroadcaster` genuinely
     bridges two independent processes, not just two tasks in one.
  3. Confirmed via direct `sqlite3` inspection that the file has exactly
     the 2 events from the proof, and via `ps` that all three processes
     really were separate PIDs throughout.
  - This run is what surfaced the `WriteQueue` socket-timeout bug: the
    first attempt had the `Writer` crash with a client-side
    `TimeoutError` after 5 idle seconds, before any event was ever
    submitted — despite `receive()`'s `timeout=0` meaning "block
    forever" at the Redis protocol level. Fixed, then the full proof
    re-run cleanly, including running the `Writer` idle past 8 seconds
    with no error before submitting anything.

## Next step

The writer/handler split works, end to end, across real processes. Open
question for the next session: what's the actual next real user of this
— e.g. running the read-throughput/combined stress scripts against a
multi-process deployment to see whether the 48-96 connection collapse
from iteration 036 actually improves, which would be the first concrete
payoff of all this architecture work.
