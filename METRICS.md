# Metrics

The relay exposes Prometheus metrics on port 9701 via
`prometheus_client`'s built-in HTTP server. Metrics are defined in
`relay/metrics.py` and instrumented in `EventStorage`.

## Available metrics

| Name | Type | Description |
|------|------|-------------|
| `relay_events_written_total` | Counter | Total event write operations committed to storage. Increments on every successful write (regular, replaceable, addressable). Does not increment for discarded events (older than existing) or ephemeral events (not stored). Increments after the database commit succeeds. |

## Design principles

- **Metrics live in the storage layer.** `EventStorage` owns its own
  instrumentation. The server doesn't touch metrics — this keeps them
  accurate regardless of how storage methods are called.

- **Counters increment after commit.** If the database commit fails,
  the counter stays accurate. Metrics reflect persisted state, not
  attempted operations.

- **Counters track operations, not state.** `EVENTS_WRITTEN` counts
  write operations, including replacements (delete + insert). Use
  `rate()` in PromQL for throughput. A future gauge can track current
  event count if needed.

## Accessing metrics

With the relay running:

```bash
curl http://localhost:9701/metrics
```

Or query via Prometheus at `http://localhost:9090` after configuring
the scrape target (see [README.md](README.md#metrics)).
