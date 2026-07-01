# 032 — Read throughput stress script

**Previous commit**: f5bc900f0b9c52a3ce26ee4cf8e8dab7e3ff8b91

## What changed

Added `stress/read_throughput.py` — a read-path stress script that seeds the
relay with events, then fires concurrent REQ queries and measures query
throughput and latency (REQ sent to EOSE received).

Arguments mirror the write script:
- `--seed` — events to pre-populate (default 1000)
- `--queries` — queries per connection (default 200)
- `--connections` — concurrent connections (default 4)
- `--limit` — events returned per query (default 100)

Also updated `.gitignore` to exclude SQLite database files and `profile*.svg`
flamegraph outputs.

## Why

The write-path stress script established write throughput baselines. A
read-path script is needed to measure query latency under concurrent load —
the other half of the relay's performance envelope.

## Decisions made

- **Filter by author, not empty filter.** Seeded events are tied to a single
  generated keypair. Querying by `authors` ensures the filter exercises the
  SQL WHERE clause rather than a full table scan, which is the realistic case.

- **Latency is REQ-to-EOSE, not per-event.** The metric captures the full
  round trip: network + storage query + sending all matching events. This is
  what a client experiences.

- **Sequential queries per connection.** Each connection sends one REQ at a
  time, waits for EOSE, then CLOSEs the subscription before sending the next.
  This keeps the accounting clean: one latency sample = one complete query.

## Observed results

Light load (2 connections, limit 50, 500 seeded events): **148 queries/s,
13ms p50**.

Heavy load (8 connections, limit 200, 10k seeded events): **25 queries/s,
316ms p50, 527ms p99**. Throughput collapsed 6× and median latency jumped
23× vs. the light run.

A py-spy flamegraph under heavy load shows two dominant costs:
- **~15% SQLite query** — fetching and deserializing 200 rows per REQ
- **~40% WebSocket frame sending** — JSON-encoding and framing 200 events
  per response, compounded by 8 connections competing for the GIL

The identified architectural alternative before a language rewrite: store
events pre-serialized in SQLite to eliminate per-event `json.dumps()` on
the read path.

## Next step

Set up Grafana + Prometheus for live metric visualization during stress runs,
then evaluate the pre-serialized storage optimization.

## Correction (per iteration 035)

Two things stated above turned out to be wrong once examined more closely:

- **"Filter by author... exercises the SQL WHERE clause rather than a full
  table scan"** — false. `EXPLAIN QUERY PLAN` (iteration 035) showed
  `authors` filtering does a full `SCAN events`; there's no index on
  `pubkey`. It's `#e`/`#p` tag filtering that hits an index, because NIP-01
  requires indexing single-letter tags, not `authors`.

- **The pre-serialized storage optimization's urgency** — the ~40%
  WebSocket-frame-sending cost above was measured returning 200 events per
  query (`--limit 200`). Re-measured with a realistic 50-event result set
  (iteration 035's `--matches` option, modeling "replies to one post"
  rather than "everything"), the query-vs-full-REQ latency gap shrank to
  single-digit-to-low-double-digit milliseconds (p50 2.5ms query / 6.8ms
  req, p99 5.0ms / 17.2ms) — not the dominant cost it appeared to be. The
  200-event scenario isn't representative of NIP-01's expected tag-query
  usage, so this optimization is deprioritized, not the next step, unless
  a concrete case for large-result-set queries emerges.
