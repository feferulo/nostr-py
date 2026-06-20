# Metrics

The relay exposes Prometheus metrics on port 9701 via
`prometheus_client`'s built-in HTTP server. Metrics are defined in
`relay/metrics.py`.

## Available metrics

| Name | Type | Description |
|------|------|-------------|
| `relay_event_processing_seconds` | Histogram | Time to process an EVENT message end-to-end, from message receipt to OK/NOTICE response. Observed on all paths: successful, rejected, and duplicate. |

## PromQL queries for stress testing

### Throughput

Events processed per second (use during active load):

```promql
rate(relay_event_processing_seconds_count[1m])
```

### Latency

p99 processing time during active load:

```promql
histogram_quantile(0.99, rate(relay_event_processing_seconds_bucket[1m]))
```

p99 over all events since relay start (works without active load):

```promql
histogram_quantile(0.99, relay_event_processing_seconds_bucket)
```

Average processing time:

```promql
relay_event_processing_seconds_sum / relay_event_processing_seconds_count
```

### Notes

- The `rate()` queries require sustained traffic to produce data.
  Short bursts followed by idle periods return zero, and
  `histogram_quantile` on zero-rate buckets shows no data.
- Use `[5m]` instead of `[1m]` for smoother graphs over longer tests.
- The non-rate `histogram_quantile` and average queries work anytime
  but reflect all events since the relay started, not just the
  current load.

## Design principles

- **Metrics live where the work happens.** Timing metrics are in
  `RelayServer` where the end-to-end processing occurs.

- **Histograms over counters for throughput.** A histogram gives both
  count (for rate) and timing distribution in one metric. A separate
  counter for event writes is redundant.

## Accessing metrics

With the relay running:

```bash
curl http://localhost:9701/metrics
```

Or query via Prometheus at `http://localhost:9090` after configuring
the scrape target (see [README.md](README.md#metrics)).
