# 041 — nginx load balancer, and the first real distributed stress numbers

**Previous commit**: 631f2e7

## What changed

- Extended `stress/combined_stress.py`'s `--url` to accept multiple
  values (`nargs="+"`), round-robining each population's workers across
  them — the minimal change needed to actually drive load against a
  multi-process deployment instead of one relay.
- Ran the full concurrency sweep twice: once against a single relay
  (reconfirming iteration 036's collapse in this environment), once
  against 4 real connection-handler processes + 1 Writer, manually
  distributing `--url` across the 4 ports. See Results below.
- That run surfaced a second Redis client-timeout bug (see Decisions) —
  `socket_connect_timeout`, distinct from iteration 040's `socket_timeout`
  fix — found only under genuinely heavy concurrent multi-process load.
- Added `nginx` as a load balancer (`loadbalancer/nginx.conf`, new
  `docker-compose.yml` service) so stress scripts and clients can go back
  to pointing at a single default URL (`ws://localhost:9700`) regardless
  of how many connection-handler processes are behind it — manually
  juggling multiple `--url` values was real, unwanted friction for
  routine iteration, even though it works.
- Added `scripts/start_distributed.py`: starts a Writer + N
  connection-handler processes (host processes, not containers) matching
  nginx's upstream config, runs until stopped.
- `relay/__main__.py` gained `--host` (default `localhost`, unchanged
  behavior) — needed because nginx reaches handlers via
  `host.docker.internal`, which requires binding `0.0.0.0`.
- Found (by asking "how does Prometheus see any of this?") and fixed a
  real gap: `monitoring/prometheus.yml` only scraped the single-process
  default port, so the existing Grafana dashboard would have silently
  shown nothing for a distributed deployment. Now scrapes all five
  possible ports (single-process default + 4 handler ports) under one
  job at once — whichever aren't running just show as `down` targets,
  harmless — and the dashboard's panel queries were changed to
  `sum(rate(...))` / `histogram_quantile(q, sum(rate(...)) by (le))` so
  they show one correct aggregate line regardless of how many instances
  are actually being scraped.
- Found (by running a sweep and noticing the relay's own connection
  logs were interleaved with the table) that `relay/__main__.py`'s
  default logging level (`INFO`) surfaced the `websockets` library's own
  per-connection open/close messages — harmless but noisy at stress-test
  volumes. Changed the default to `WARNING` (`--debug` still gives
  `DEBUG`).
- A second, distinct interleaving problem in the same investigation:
  `combined_stress.py`'s own progress messages ("Seeding N events...",
  "Running for Xs...", the writer-pool-exhaustion warning) were plain
  `print()` calls sharing stdout with the sweep table, so redirecting
  stdout to a file (`> results.txt`) still captured a mix of both.
  Fixed in two steps: first moved these calls to `file=sys.stderr`,
  then — prompted by "why print in the first place, why not standard
  logging?" — replaced them with calls through a module-level `logger`
  instead, configured once via `logging.basicConfig(level=logging.INFO,
  format="%(message)s")`. `print()` stays for the actual output (the
  table, `print_result()`'s summaries) — see Decisions for why mixing
  the two, rather than picking one exclusively, is the right split here.

## Why

Iteration 040 proved the writer/handler split works across real
processes, but the natural next step — does it actually help the
concurrency collapse from iteration 036? — required running the same
stress sweep against both topologies and comparing. Once that worked (by
hand, juggling 4 URLs), it was clear that friction would discourage
actually re-running this kind of comparison in the future, so it was
worth removing before moving on.

## Decisions made

- **Only `nginx` is containerized; Writer and handlers stay on the
  host.** Considered dockerizing everything for a single `docker
  compose up` workflow. Rejected: this project exists to measure
  Python's real performance characteristics, and putting the actual
  measured components behind Docker's network virtualization would add
  an unknown, variable cost to every future comparison — undermining the
  same kind of careful isolation that found both Redis timeout bugs this
  session. nginx's overhead isn't the same kind of confound, since it's
  new infrastructure being added on purpose and a real deployment would
  pay the same cost.

- **`socket_connect_timeout=None` added alongside iteration 040's
  `socket_timeout=None`**, in both `WriteQueue` and (proactively)
  `RedisBroadcaster`. Neither of these two bugs was reachable by
  anything short of genuinely heavy concurrent load across real
  processes — confirmation that the "prove it for real" instinct from
  iteration 040 was worth keeping, not a one-time exercise.

- **`scripts/start_distributed.py` handles `SIGTERM`, not just
  `KeyboardInterrupt`.** Found by killing the script with plain `kill`
  and checking `ps` — Python doesn't raise `KeyboardInterrupt` for
  `SIGTERM`, so it silently skipped the cleanup path and orphaned every
  child process, exactly the failure mode the script exists to prevent.

## Results: does horizontal scaling actually help?

Same relay code, same sweep levels, only difference is 1 process vs. 4
connection-handler processes (+ 1 Writer, + Redis):

| Level | Baseline Write/s | Distributed Write/s | Baseline Write p99 | Distributed Write p99 | Baseline Read/s | Distributed Read/s | Baseline Read p99 | Distributed Read p99 | Baseline Fanout/s | Distributed Fanout/s |
|---|---|---|---|---|---|---|---|---|---|---|
| 1w+1r+1s | 116.1 | 38.5 | 18ms | 51ms | 115.2 | 109.7 | 18ms | 17ms | 116.1 | 38.5 |
| 2w+2r+2s | 123.8 | 51.9 | 23ms | 84ms | 123.4 | 134.2 | 23ms | 34ms | 247.4 | 103.7 |
| 4w+4r+4s | 120.7 | 71.2 | 44ms | 129ms | 120.5 | 134.4 | 44ms | 63ms | 482.0 | 284.4 |
| 8w+8r+8s | 101.8 | 67.6 | 103ms | 296ms | 101.6 | 123.5 | 103ms | 182ms | 809.3 | 394.0 |
| 16w+16r+16s | 79.2 | 62.5 | 218ms | 833ms | 78.7 | 116.3 | 204ms | 484ms | — | 159.2 |
| **32w+32r+32s** | **36.4** | **48.8** | **22135ms** | **9779ms** | **36.2** | **88.5** | **22151ms** | **9564ms** | **—** | **45.2** |

**Reads are the clear win.** Baseline collapses from 120 to 36 q/s as
concurrency rises, p99 exploding to 22s. Distributed reads barely move
(109-134 q/s at every level) — at the worst level, 88.5 q/s vs. 36.2
(2.4x better), p99 9.6s vs. 22.2s (2.3x better).

**Writes trade low-concurrency latency for high-concurrency resilience.**
Slower at light load (every write now pays a real Redis round trip
instead of a direct call), but the gap closes and reverses at the
collapse point: 48.8 vs 36.4 q/s, p99 less than half (9.8s vs 22.1s) —
even though every write still funnels through the same single Writer by
design. The benefit is indirect: that Writer no longer shares an event
loop with 96 clients' websocket I/O.

**Fanout survives entirely** where baseline fails outright (zero
throughput) at both 16w and 32w.

Two honest caveats: distributed writes are genuinely worse at low
concurrency, and 9-10s p99 at the highest level is still bad — this
raises the ceiling, it doesn't eliminate it. Pushed past 32-per-population,
the same kind of collapse would likely reappear, just later. That's
exactly what horizontal scaling is supposed to do, not a flaw in it.

## Verification

- `uv run pytest -q` — 87/87 pass throughout (no relay logic changed
  beyond the two timeout fixes).
- `uv run mypy relay/ scripts/` — clean.
- End-to-end nginx proof: started the distributed deployment via
  `scripts/start_distributed.py`, confirmed a plain `websockets.connect`
  to `ws://localhost:9700` round-trips an `EVENT`/`OK` through nginx to a
  handler. Confirmed round-robin distribution is real (not concentrated
  on one handler) by checking each handler's own
  `relay_event_processing_seconds_count` after running
  `combined_stress.py` with *no* `--url` override — its plain default,
  same as against a single-process relay.
- Confirmed `SIGTERM` handling fix directly: sent `SIGTERM` to the
  supervisor script and verified via `ps` that the Writer and all 4
  handlers were gone afterward (they weren't, before the fix).
- Confirmed the logging/print split end-to-end: ran a sweep with stdout
  redirected to a file — the file contained only the table (header,
  columns, per-level rows), with the relay's own connection logs and
  `combined_stress.py`'s own seeding/progress/warning messages all
  visible separately on the terminal (stderr) instead.
- Confirmed the Prometheus/Grafana fix end-to-end: restarted both
  containers, confirmed all 5 configured targets appear (`:9701` down,
  the 4 handler ports up, once the distributed deployment was running),
  generated real traffic through nginx, and confirmed both
  `sum(rate(relay_event_processing_seconds_count[1m]))` and the
  `histogram_quantile(q, sum(rate(...)) by (le))` latency query each
  return one sensible aggregate number (not 4 separate per-instance
  series) via Prometheus's HTTP API directly, then confirmed via
  Grafana's own dashboard API that the provisioned panels actually use
  these updated queries.

Also fixed while polishing: `scripts/start_distributed.py` and
`scripts/verify_multiprocess.py` both used `RawDescriptionHelpFormatter`
alone (to preserve their module docstrings' line breaks in `--help`),
which doesn't show each argument's default the way the rest of the
project's scripts (`ArgumentDefaultsHelpFormatter`) do — neither
formatter alone does both. Fixed with a small combined formatter class
in each file. Also surfaced that `--redis-url` in both scripts had no
`help=` text at all, so even the combined formatter had nothing to
attach a default to — `ArgumentDefaultsHelpFormatter` only appends
`(default: ...)` to help text that already exists.

## Next step

None specific — this closes out the "does the architecture actually
help" question with real numbers. Future work on this would likely be
either pushing the sweep to higher concurrency to see where the
distributed setup's own ceiling sits, or trying a different handler
count to characterize how the ceiling moves with N.
