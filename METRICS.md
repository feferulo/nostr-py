# Metrics

The relay exposes Prometheus metrics on port 9701 via
`prometheus_client`'s built-in HTTP server. Metrics are defined in
`relay/metrics.py`.

## Available metrics

| Name | Type | Description |
|------|------|-------------|
| `relay_event_processing_seconds` | Histogram | Time to process an EVENT message end-to-end, from message receipt to OK/NOTICE response. Observed on all paths: successful, rejected, and duplicate. |

## Useful PromQL queries

- `rate(relay_event_processing_seconds_count[1m])` — events processed
  per second.
- `histogram_quantile(0.99, rate(relay_event_processing_seconds_bucket[1m]))` —
  p99 processing latency.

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
