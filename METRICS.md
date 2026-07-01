# Metrics

The relay exposes Prometheus metrics on port 9701 via
`prometheus_client`'s built-in HTTP server. Metrics are defined in
`relay/metrics.py`.

## Available metrics

| Name | Type | Description |
|------|------|-------------|
| `relay_event_processing_seconds` | Histogram | Time to process an EVENT message end-to-end, from message receipt to OK/NOTICE response. Observed on all paths: successful, rejected, and duplicate. |
| `relay_query_seconds` | Histogram | Time to execute the storage query for a REQ message. Measures only the database query, not filter validation or response sending. |
| `relay_req_seconds` | Histogram | Time to process a REQ message end-to-end, from message receipt to EOSE sent. Includes filter validation, the storage query, and sending every matched event over the WebSocket. The gap between this and `relay_query_seconds` isolates serialization/send cost from query cost. |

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

### Query latency

Average query time:

```promql
relay_query_seconds_sum / relay_query_seconds_count
```

p99 query time (cumulative):

```promql
histogram_quantile(0.99, relay_query_seconds_bucket)
```

### Isolating query cost vs. send cost

Plot p50 of `relay_query_seconds` against p50 of `relay_req_seconds` on the
same panel. A large, stable gap between the two means time is going into
serializing and sending matched events over the WebSocket, not the SQL
query itself:

```promql
histogram_quantile(0.5, rate(relay_query_seconds_bucket[1m]))
histogram_quantile(0.5, rate(relay_req_seconds_bucket[1m]))
```

### Notes

- The `rate()` queries require sustained traffic to produce data.
  Short bursts followed by idle periods return zero, and
  `histogram_quantile` on zero-rate buckets shows no data.
- Use `[5m]` instead of `[1m]` for smoother graphs over longer tests.
- The non-rate `histogram_quantile` and average queries work anytime
  but reflect all events since the relay started, not just the
  current load.

## CPU profiling with py-spy

[`py-spy`](https://github.com/benfred/py-spy) is included as a dev dependency
for sampling profiling during stress runs. It produces flamegraph SVGs without
modifying the relay code.

Launch the relay under py-spy and run a stress script against it:

```bash
# Terminal 1 — relay under py-spy (records for 30s then exits)
uv run py-spy record -o profile.svg -d 30 -- .venv/bin/python3 -m relay --db relay.db

# Terminal 2 — drive load while py-spy is sampling
uv run python stress/write_throughput.py --count 500 --connections 4
```

Open `profile.svg` in a browser when done. Useful flags:

- `-d <seconds>` — stop after this many seconds (default: unlimited)
- `-r 200` — sample 200 times/sec instead of the default 100
- `-f speedscope` — output for [speedscope.app](https://www.speedscope.app) (interactive)
- `--gil` — only sample threads holding the GIL (isolates CPU-bound Python from I/O wait)

> **Note:** On Linux, `ptrace_scope=1` prevents attaching to an already-running
> process. Always launch the relay via py-spy using `--` rather than attaching
> by PID.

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

Or bring up Prometheus and Grafana together:

```bash
docker compose up -d
```

- Prometheus UI: `http://localhost:9090` — already scraping the relay
  (see `monitoring/prometheus.yml`).
- Grafana: `http://localhost:3000` (`admin`/`admin`) — the Prometheus
  datasource and a starter dashboard ("Nostr Relay - Stress Testing")
  are auto-provisioned, with panels for event write throughput, event
  processing latency (p50/p99), query throughput, and query latency
  (p50/p99).

The relay runs on the host, not in a container. Prometheus reaches it
via `host.docker.internal:9701`.
