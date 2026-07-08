# 043 — send-path CPU: compression off, serialize fanout events once

**Previous commit**: a45a08f (iteration 042)

## What changed

- `RelayServer.run()` (`relay/server.py`) now passes `compression=None`
  to `websockets.serve`, disabling WebSocket per-message deflate.
- `RelayServer._notify_subscribers` (`relay/server.py`) now serializes the
  event body once per published event and reuses it across all matching
  subscribers, encoding only the small per-subscription `sub_id` inside
  the fanout loop, instead of calling
  `json.dumps(["EVENT", sub_id, event])` (which re-encodes the whole
  event) once per subscriber.
- Added `tests/relay/test_compression.py`
  (`test_server_does_not_negotiate_permessage_deflate`) and
  `test_fanout_delivers_identical_event_to_multiple_subscribers` in
  `tests/relay/test_event_broadcasting.py`.

## Why

An architecture-review pass profiled the single-process relay under load
with `py-spy` to test a specific hypothesis: that the relay is a single
event-loop thread doing all its work inline, with nothing offloaded, so
under concurrency it becomes CPU-bound with no parallelism to absorb the
work. The profile confirmed the structural claim — ~75% of on-CPU
samples were inside the one `_handle_connection` coroutine and the loop
was essentially never idle — but corrected the *attribution*. The
initial guess was that Schnorr signature verification would dominate; it
was ~1.5%. The real cost was the outbound send path.

On-CPU self-time breakdown under a 24-writer + 24-reader + 24-subscriber
load (`py-spy record --format raw --rate 50 --nonblocking`, ~25s window):

| Category                | Before |
|-------------------------|-------:|
| socket write/send       |  30.5% |
| SQLite (`storage.py`)   |  20.2% |
| permessage-deflate zlib |  12.2% |
| JSON encode/decode      |  10.8% |
| websockets (other)      |   5.0% |
| Schnorr + SHA-256       |   1.5% |

Two of these are cheap to attack without touching the storage layer or
changing observable behavior:

1. **permessage-deflate** was spending ~12% of event-loop CPU compressing
   many small JSON frames — bandwidth savings that don't matter for a
   LAN/localhost relay, paid for in loop time that blocks every
   connection.
2. **JSON in fanout** re-encoded the identical event once per matching
   subscriber. Because fanout runs on the single shared broadcaster task
   (`_consume_broadcaster`), that redundant work blocks all connections,
   and it scales with subscriber count — exactly the regime the relay is
   meant to scale into.

## Measurements

**#1 — compression off (same load, before vs after):** permessage-deflate
went from 12.2% of on-CPU time to 0.0%; the reclaimed slice redistributed
onto real work (the other categories' shares rose while their absolute
work did not shrink).

**#2 — serialize once (direct micro-benchmark, old vs new path, verified
byte-identical output):** the saving scales with fanout, as expected —
negligible at one subscriber (nothing to reuse), large under real fanout.

| Subscribers/event | Old (encode per sub) | New (encode once) | Speedup |
|------------------:|---------------------:|------------------:|--------:|
|                 1 |              37.8 µs |           34.7 µs |   1.09× |
|                 8 |             227.9 µs |           58.9 µs |   3.87× |
|                24 |             682.7 µs |          107.7 µs |   6.34× |
|                64 |            1900.4 µs |          239.5 µs |   7.93× |
|               256 |            6063.3 µs |          639.2 µs |   9.49× |

At 24 subscribers that is ~575 µs of event-loop time saved per published
event — time that was previously blocking every other connection on the
shared broadcaster task. The balanced-load profile does **not** show #2
directly, because its JSON cost is dominated by the REQ read path (each
reader query matched ~100 seeded events and serialized all of them),
which #2 does not touch; hence the separate micro-benchmark.

## Decisions made

- **`compression=None` is a deliberate policy choice, not a default.**
  websockets enables per-message deflate by default; we turn it off
  because this relay's hot path is many small JSON frames on the event
  loop, where compression CPU costs more than the bandwidth it saves in
  the deployments this project measures (localhost / LAN stress tests).

- **#1 is proper red→green TDD; #2 is a profile-driven refactor guarded
  by a green suite.** `test_compression.py` fails against the old code
  (permessage-deflate negotiated) and passes after. #2 changes no
  observable behavior — the new f-string reproduces
  `json.dumps(["EVENT", sub_id, event])` byte-for-byte, including
  JSON-escaped `sub_id`s — so no behavioral test can go red→green for it.
  It is treated as a refactor under rule 2 ("refactor only with a green
  suite"), with the redundant per-subscriber encoding proven by the
  micro-benchmark above rather than by a unit test, and correctness
  guarded by the new two-subscriber fanout test plus the existing
  stale-connection tests.

- **`json.dumps(sub_id)` in the fanout loop, not raw string
  interpolation.** `sub_id` is arbitrary client-supplied text (validated
  only for length, 1–64 chars, not character set), so it can contain
  characters that require JSON escaping. `json.dumps(sub_id)` produces
  the correctly-quoted, escaped string; it is cheap (a ≤64-char string)
  next to the event body, which is the thing that stopped being
  re-encoded. Restricting the sub_id character set instead would reject
  inputs currently accepted — a behavior change no test requires.

## Verification

- `uv run pytest tests/relay/test_compression.py -q` — the compression
  test fails against the old code (asserts `PerMessageDeflate` present),
  passes after `compression=None`.
- `uv run pytest -q` — 91/91 with Redis running (`docker compose up -d
  redis`); the Redis-backed tests are the only ones that need it.
- Byte-identical wire output for the fanout refactor confirmed against
  `json.dumps(["EVENT", sub_id, event])` for normal and escaped sub_ids.

## Next step

The remaining large on-CPU slices are socket writes (~30%, largely
inherent to pushing frames) and SQLite (~24%). SQLite is the natural
`run_in_executor` (or connection-pool) candidate: it is synchronous on
the loop today, and the deliberately-unindexed `authors`/`kinds` filters
do full table scans whose tail latency blocks all connections. That is a
larger change touching the storage layer, deferred to its own iteration.
