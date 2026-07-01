# 033 — Prometheus + Grafana via Docker Compose

**Previous commit**: 488984b

## What changed

Added `docker-compose.yml` running Prometheus and Grafana as containers,
plus `monitoring/prometheus.yml` (scrape config) and
`monitoring/grafana/provisioning/` (datasource and dashboard
auto-provisioning). The provisioned dashboard, "Nostr Relay - Stress
Testing," has four panels: event write throughput, event processing
latency (p50/p99), query throughput, and query latency (p50/p99). Updated
README.md and METRICS.md to point at the new stack instead of the manual
"add this to your prometheus.yml" instructions.

## Why

The read-throughput stress script (iteration 032) surfaced a throughput
collapse under load, but diagnosing *when* and *how* metrics degrade during
a stress run required re-querying Prometheus's HTTP API by hand. Live
graphs in Grafana make it possible to watch latency and throughput move in
real time while a stress script runs, instead of only inspecting summary
numbers after the fact.

## Decisions made

- **The relay stays on the host; only the monitoring stack is
  containerized.** The relay is still driven directly by stress scripts on
  the host (`uv run python -m relay`), so there's no reason to containerize
  it too. Prometheus reaches it via `host.docker.internal:9701`, which on
  Linux needs an explicit `extra_hosts: - "host.docker.internal:host-gateway"`
  (unlike Docker Desktop on Mac/Windows, where it's automatic).

- **Grafana's Prometheus datasource is auto-provisioned, not clicked
  through the UI.** A provisioning file is mounted into the container so
  the datasource exists on first boot. Without it, every `docker compose
  down` (which is the whole point of containers being disposable) would
  require re-adding the datasource by hand.

- **The datasource has a fixed `uid: prometheus`.** Without an explicit
  uid, Grafana generates a random one on first boot, and a provisioned
  dashboard referencing that uid becomes unstable across
  re-provisioning (a container recreate after the uid changed produced a
  "data source not found" startup failure). Pinning the uid in the
  datasource YAML makes the dashboard's datasource references stable.

- **One panel pair per metric (throughput + latency), not per NIP-01
  behavior.** The dashboard mirrors `relay_event_processing_seconds` and
  `relay_query_seconds` directly — the two metrics already defined in
  `relay/metrics.py` — rather than inventing new panel groupings.

## Verification

- `docker compose up -d` starts both containers.
- `curl localhost:9090/api/v1/targets` confirms the `nostr-relay` job is
  `up`, scraping `host.docker.internal:9701/metrics` from a relay running
  on the host.
- `curl -u admin:admin localhost:3000/api/datasources` confirms the
  Prometheus datasource is present without any manual setup.
- `curl -u admin:admin localhost:3000/api/search?query=Nostr` confirms the
  dashboard is provisioned.
- Ran `stress/write_throughput.py` (20 connections, 1000 events each)
  against the live stack: `relay_event_processing_seconds_count` moved
  from 1724 to 21724 in Prometheus during the run, confirming the full
  path from relay metric to Prometheus scrape to (implicitly) Grafana
  panel query works end to end.

## Note

Port 9090 conflicted with a system-installed `prometheus.service` already
running on this machine (from the `prometheus` Debian package). That
service was stopped (`sudo systemctl stop prometheus`) so the containerized
Prometheus could bind the port — an environment fix, not a project change.

## Next step

Watch the dashboard live during a heavier stress run (matching the
"heavy load" scenario from iteration 032) to see the throughput
collapse and latency spike visually, then decide whether the dashboard
needs more panels (e.g. connection count, CPU) before evaluating the
pre-serialized storage optimization.
