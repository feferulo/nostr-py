# 031 — Query time histogram and profiling tooling

**Previous commit**: 909edb1a0c1bc51c53dd97e5476ded73d68c0067

## What changed

Added `QUERY_TIME` (`relay_query_seconds`) histogram to `relay/metrics.py`
and instrumented `relay/server.py` to observe it on every valid REQ message.
The observation wraps only the `storage.query()` call — filter validation and
response sending are excluded — so the metric measures pure storage latency.

Three tests in `tests/relay/test_metrics.py` verify:
- A valid REQ records exactly one observation.
- Three sequential REQs record three observations (one each).
- An invalid REQ that is rejected before reaching storage records zero
  observations.

Added `py-spy` as a dev dependency and documented the profiling workflow in
`METRICS.md`.

## Why

`EVENT_PROCESSING_TIME` covers write-path latency end-to-end. The read path
(REQ → query → EOSE) needed its own histogram to separate storage query time
from the rest of the request cycle, making it possible to identify whether
slowdowns originate in the SQLite query or in the surrounding server logic.

`py-spy` is needed to profile hot paths during stress testing without
modifying application code.

## Decisions made

- **Observation scope is storage query only.** The timer starts immediately
  before `storage.query()` and stops immediately after. This makes
  `relay_query_seconds` a pure storage metric, parallel in scope to
  `relay_event_processing_seconds`.

- **Invalid REQs are not observed.** A REQ that fails filter validation never
  reaches storage, so timing it would mix validation overhead into a metric
  meant to measure query latency.

- **`py-spy` is a dev dependency, not runtime.** Only needed for profiling
  during stress testing; the production relay does not import it.

- **Profiling analysis deferred.** A preliminary write-path run shows
  WebSocket I/O dominating at low throughput (~200 events/sec), which is
  expected and not actionable yet. Meaningful profiling results require
  both write and read stress scripts pushing the relay near its ceiling.

## Next step

Add a read-path stress script, then run write and read profiling sessions
at higher concurrency to establish a baseline and identify real bottlenecks.
