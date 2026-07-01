# 034 — Full REQ latency metric

**Previous commit**: fec072a

## What changed

Added `relay_req_seconds`, a histogram timing the full REQ path (message
receipt through EOSE sent), alongside the existing `relay_query_seconds`
(storage query only). Updated the Grafana "Query latency" panel to plot
both metrics' p50/p99 together, and documented the new PromQL pattern in
METRICS.md.

## Why

Watching the read-throughput stress test live in Grafana (iteration 033's
dashboard) showed `relay_query_seconds` staying flat and fast (~60ms p50)
even while the stress script's own client-side measurement reported
~600ms p50. `relay_query_seconds` only covers `storage.query()` — the rest
of the REQ handling (filter validation, JSON-serializing and sending every
matched event over the WebSocket) wasn't visible in Prometheus at all. The
gap could only be found by manually comparing the dashboard against the
script's own printed output, which isn't something a live dashboard can
surface on its own.

## Decisions made

- **Added a new metric rather than replacing `relay_query_seconds`.** The
  DB-only metric is still valuable for isolating storage cost; the new
  metric complements it. See DECISIONS.md.

- **Test-first**: added `test_req_time_observed_on_valid_req` and
  `test_req_time_not_observed_on_invalid_req` to
  `tests/relay/test_metrics.py` (mirroring the existing `QUERY_TIME`
  tests) before touching `relay/metrics.py` or `relay/server.py`.
  Confirmed the import failure first, then implemented.

- **Timed around the same code path REQ already uses**, from `req_start =
  time.monotonic()` right after the "REQ requires..." length check, to
  `REQ_TIME.observe(...)` right after the EOSE is sent — no new control
  flow, just two new instrumentation points bracketing the existing logic.

## Verification

- `uv run pytest` — all 69 tests pass (67 existing + 2 new).
- Restarted the relay, confirmed `relay_req_seconds_*` appears in
  `/metrics`.
- Restarted the Grafana container, confirmed the dashboard API reflects
  the updated panel with all four series (`query p50`, `query p99`,
  `req p50`, `req p99`).
- Ran a light-load read stress test (500 seed, 4 connections, 100 limit):
  `relay_query_seconds` p50 = 2.5ms vs. `relay_req_seconds` p50 = 14ms —
  the gap is visible and consistent with the earlier heavy-load
  observation, just smaller in absolute terms at light load.

## Next step

Run a heavy-load stress test again and watch the new panel live to
confirm the query-vs-req gap widens the way the py-spy flamegraph
predicted, then move on to evaluating the pre-serialized storage
optimization.
