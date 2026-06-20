# 030 — Prometheus metrics

**Previous commit**: 3cf9e91bfbb1418e18ecbb45aa32cdc5f47af2db

## What changed

Added `prometheus_client` as a runtime dependency and created
`relay/metrics.py` with an `EVENTS_STORED` counter. The relay's
`__main__.py` starts a Prometheus HTTP server on port 9701 alongside
the WebSocket relay on port 9700.

The counter is incremented in `EventStorage` (not in the server):
- `add` — increments after commit.
- `store_replaceable` / `store_addressable` — increments only when
  there is no existing event (net new), and only after commit.
- Ephemeral events don't touch storage, so the counter is unaffected.

Six tests verify the counter tracks the actual database state across
all event kind paths.

## Why

Stress testing requires instrumentation to identify bottlenecks.
Without metrics, stress tests only show "it was slow" rather than
"it was slow because of X." Prometheus was chosen per the project's
earlier decision to use it for observability.

## Decisions made

- **Metrics live in the storage layer, not the server.** The server
  shouldn't know about storage metrics — `EventStorage` owns its own
  instrumentation. This keeps the metric accurate regardless of how
  the storage methods are called.

- **Counter increments after commit.** If the commit fails, the
  counter stays accurate. The metric reflects persisted state, not
  attempted operations.

- **Net new events only.** Replaceable and addressable replacements
  (delete old + insert new) don't increment — the event count didn't
  grow. Discarded events (older than existing) also don't increment.

- **Separate HTTP port for metrics (9701).** The relay's main port
  is WebSocket-only. `prometheus_client.start_http_server` runs a
  simple WSGI server on a different port. No routing complexity.

## Next step

Add more metrics (event processing time, query time, active
connections, active subscriptions), then write the first stress test.
