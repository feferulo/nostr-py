# 030 — Prometheus metrics

**Previous commit**: 3cf9e91bfbb1418e18ecbb45aa32cdc5f47af2db

## What changed

Added `prometheus_client` as a runtime dependency and created
`relay/metrics.py` with an `EVENTS_WRITTEN` counter. The relay's
`__main__.py` starts a Prometheus HTTP server on port 9701 alongside
the WebSocket relay on port 9700.

The counter tracks write operations and is incremented in
`EventStorage` (not in the server):
- `add` — increments after commit.
- `store_replaceable` / `store_addressable` — increments after commit
  for every successful write, including replacements. Does not
  increment when an event is discarded (older than existing).
- Ephemeral events don't touch storage, so the counter is unaffected.

Eight tests verify the counter across all event kind paths.

The relay entry point now accepts `--port` (default 9700) and `--db`
(default `:memory:`) via argparse.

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

- **Counter tracks write operations, not net state.** Originally
  named `EVENTS_STORED`, the counter was renamed to `EVENTS_WRITTEN`
  because replaceable/addressable replacements are write operations
  and should be counted. Only discards (nothing written) and ephemeral
  events don't increment. Use `rate()` in PromQL for throughput.

- **Separate HTTP port for metrics (9701).** The relay's main port
  is WebSocket-only. `prometheus_client.start_http_server` runs a
  simple WSGI server on a different port. No routing complexity.

- **`METRICS.md` for metric documentation.** Each metric is listed
  with its type, description, and behavior. Design principles for
  adding future metrics are documented there.

## Next step

Add more metrics (event processing time, query time, active
connections, active subscriptions), then write the first stress test.
