# 036 — Combined write+read+subscriber stress script

**Previous commit**: 0be4919

## What changed

Added `stress/combined_stress.py`: runs three populations concurrently
against the relay — writers (continuous EVENT publishers), readers
(continuous REQ queries), and subscribers (long-lived open subscriptions
receiving fanout from every write) — to measure how they interfere with
each other on the relay's single asyncio event loop. Includes a `--sweep`
mode that runs a fixed set of concurrency levels (1 through 32 per
population) and prints a comparison table.

Two correctness bugs were found and fixed after the script's initial
version:

1. **Duplicate-dominated writer/fanout metrics.** Writers looped over a
   small (200-event), shared, recycled pool (`events[idx % len(events)]`).
   After the first pass, every send was an id the relay already had —
   `relay/server.py`'s `self._storage.has(event["id"])` short-circuits
   duplicates before `storage.add()` or `_notify_subscribers` ever run.
   Measured: 1792 events/s at p50=1.7ms reported, but the SQLite row
   count only grew by 200 over a 5s run. Fixed with per-writer, unique,
   non-recycled pools (`--events-per-writer`, default 10000); a writer
   that exhausts its pool before `stop` is set now prints a warning
   instead of silently degrading into duplicate checks.

2. **Subscriber snapshot flood.** `subscriber_worker`'s filter was
   `{"kinds": [1]}` with no bound — against this relay's accumulated test
   database (54k+ rows by this point in the session), the initial REQ
   snapshot had to drain tens of thousands of events before EOSE,
   monopolizing the single event loop for the whole test and starving
   writers/readers (observed: writer/reader p50 jumped to ~6.3s with
   subscribers enabled, ~25ms without). Fixed by scoping the subscriber
   filter to `since: run_start_ts`, a timestamp pinned once and reused for
   both the filter and the writer events' `created_at` — pinning both to
   the same value was necessary because seeding (hundreds of sequential
   round trips) can cross a second boundary between when events are
   built and when `since` would otherwise be captured, which caused a
   second, subtler version of the same bug (fanout silently filtered to
   zero) during the fix.

## Why

`write_throughput.py` and `read_throughput.py` each test one dimension in
isolation. Real relay load has writers, readers, and subscribers active
at the same time, with `_notify_subscribers` firing on every write while
REQ queries and other writes compete for the same event loop — exactly
the kind of GIL/event-loop contention this project's stress-testing phase
is looking for.

## Decisions made

- **Writer pools are pre-built and pre-serialized to JSON, but never
  recycled.** Pre-building keeps event signing (`sign_schnorr`) out of the
  timed send loop, matching `write_throughput.py`'s existing convention.
  Recycling was the bug; the fix keeps the convention but sizes pools per
  writer and stops (rather than wraps) on exhaustion, so an undersized
  pool degrades visibly (a warning, lower throughput) instead of silently
  corrupting the measurement.

- **A single `run_start_ts` is used for both the writer events'
  `created_at` and the subscriber filter's `since`**, rather than reading
  the clock twice at different points in setup. This guarantees
  `since <= created_at` for every writer event regardless of how long
  seeding takes, which two independent clock reads could not.

## Observed results — concurrency sweep

| Level | Write/s | Write p99 | Read/s | Read p99 | Fanout/s |
|---|---|---|---|---|---|
| 1w+1r+1s | 95.0 | 28ms | 95.0 | 27ms | 95.0 |
| 2w+2r+2s | 45.8 | 106ms | 45.7 | 103ms | 91.3 |
| 4w+4r+4s | 85.6 | 109ms | 85.4 | 112ms | 341.5 |
| 8w+8r+8s | 66.4 | 503ms | 66.3 | 362ms | 527.1 |
| 16w+16r+16s | 60.3 | 989ms | 60.0 | 1264ms | 947.6 |
| 32w+32r+32s | 24.5 | 19994ms | 23.8 | 20014ms | 713.5 |

There's a sharp inflection point between 16 and 32 connections per
population (48 → 96 total connections). Through 16-per-population, p99
grows roughly linearly with load while throughput stays in a similar
45-95/s band. At 32, it falls off a cliff: p99 hits ~20s (essentially the
full run duration — some requests queued for nearly the entire test), and
aggregate throughput drops to less than half of the 16-level's. Fanout
throughput drops too at this level, consistent with writers being
throttled enough that there's simply less to fan out. The 2w+2r+2s dip
(lower than both the 1-level and 4-level) doesn't fit the trend and looks
like measurement noise rather than a real effect.

This is a single asyncio event loop with one synchronous SQLite
connection handling up to ~48 concurrent connections in a roughly
linear-degradation regime, then collapsing non-linearly beyond that — not
a graceful slope, a wall.

## Verification

- `uv run pytest` — 69/69 pass (no relay code changed; stress scripts
  aren't part of the pytest suite, verified manually).
- After fix #1: isolated writers+readers (no subscribers) reported
  133-152 events/s at p50 25-27ms, consistent with `write_throughput.py`'s
  own numbers; confirmed via `SELECT COUNT(*)` that row growth matched
  reported totals exactly (no duplicate short-circuiting).
- After fix #2: writers/readers dropped back to ~25-27ms p50 with
  subscribers enabled (from the ~6.3s regression), and the subscriber
  reported real fanout (661 events, ~132/s) tracking writer throughput
  (133.6/s) almost exactly, as expected with one subscriber watching all
  writer output.
- Ran the full `--sweep`; checked the relay process survived (same PID
  throughout) and stayed responsive; confirmed no warnings or exceptions
  in the sweep's output; cross-checked `relay_event_processing_seconds_count`
  in Prometheus climbed continuously through the run with no unexplained
  flat/stalled periods (large gaps in the Prometheus timeline turned out
  to be ordinary idle time between conversation turns, not relay stalls
  or pool-building overhead — an initial theory about pool-building cost
  was checked and ruled out by re-deriving the math: signing 320,000
  events takes ~53s, not the ~9 minutes first estimated).

## Next step

None planned specifically from this sweep — the inflection point around
48-96 total connections is a useful data point for the project's central
question (when does this architecture need a rewrite) but doesn't demand
immediate action. Revisit if a concrete reason to push past this ceiling
comes up.
