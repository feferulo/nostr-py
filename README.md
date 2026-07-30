<p align="center">
  <img src="https://raw.githubusercontent.com/mbarulli/nostr-logo/main/PNG/nostr-logo-purple-on-white-929x363.png" alt="nostr" width="400">
</p>

<h1 align="center">nostr-py</h1>

<p align="center">
  A NIP-01 Nostr relay and client implementation in Python.
</p>

---

## What is this

A from-scratch implementation of the [Nostr](https://github.com/nostr-protocol/nostr) base protocol ([NIP-01](https://github.com/nostr-protocol/nips/blob/master/01.md)), developed using strict TDD. The project includes three packages:

- **`nostr/`** -- shared protocol primitives (event building, id computation, Schnorr signing/verification).
- **`relay/`** -- a WebSocket relay server that accepts events, validates them, stores them in SQLite, and serves them to subscribers.
- **`client/`** -- a minimal client that connects to a relay, publishes events, subscribes, and receives events.

## Requirements

- Python >= 3.12
- [uv](https://docs.astral.sh/uv/) for dependency management

## Setup

```bash
uv sync
git config core.hooksPath .githooks
```

The second command activates the pre-commit hook that runs `mypy` and
blocks commits that fail type checking. It's per-clone, not automatic —
git doesn't activate hooks from repo content on its own, so this is a
one-time step for every clone (including this one).

## Running tests

```bash
uv run pytest -v
```

## Starting the relay

```bash
uv run python -m relay
uv run python -m relay --port 9700 --db relay.db
```

This starts the relay on `ws://localhost:9700` (default) and exposes
Prometheus metrics at `http://localhost:9701/metrics`. Use `--db` to
persist events to a file instead of in-memory storage.

## Running a distributed (multi-process) deployment

```bash
docker compose up -d                        # starts redis + the nginx load balancer, among others
uv run python scripts/start_distributed.py  # starts a Writer + 4 connection-handler processes
```

Both stay running until you stop them (Ctrl+C for the second command).
Once both are up, everything — the relay client, `nak`, any stress
script — points at `ws://localhost:9700`, the *same* default URL as a
single-process relay. nginx (`loadbalancer/nginx.conf`) transparently
round-robins each new connection across the 4 handler processes, so
nothing needs to know it's talking to a distributed deployment instead
of one relay. `--handlers N` changes the count, but must match the
number of `server` entries in `loadbalancer/nginx.conf`'s `upstream`
block if you change it.

With both running, stress scripts need no special flags — they already
default to `ws://localhost:9700`:

```bash
uv run python -m stress.combined_stress --sweep
```

The Writer and connection-handler processes run as plain host processes
(not containers) — see DECISIONS.md for why: containerizing the actual
components being measured would add Docker network overhead that could
skew stress-test results.

## Metrics

The relay exposes Prometheus metrics on port 9701. A Prometheus + Grafana
stack is provided via Docker Compose:

```bash
docker compose up -d
```

Prometheus (`http://localhost:9090`) is pre-configured to scrape the
host-run relay, and Grafana (`http://localhost:3000`, `admin`/`admin`)
comes up with the Prometheus datasource already provisioned.
See [METRICS.md](METRICS.md) for the full list of available metrics.

## Using the client

```python
import asyncio
from client.client import NostrClient

async def main():
    async with NostrClient("ws://localhost:9700") as client:
        ok = await client.publish("hello nostr")
        print(ok)  # ["OK", "<event_id>", true, ""]

        await client.subscribe("my-sub", {"kinds": [1]})
        event = await client.next_event("my-sub")
        print(event["content"])

        await client.close("my-sub")

asyncio.run(main())
```

## Integration testing with nak

[nak](https://github.com/fiatjaf/nak) (the nostr army knife) can be used for manual integration testing against the running relay:

```bash
nak event -k 1 -c "hello" ws://localhost:9700
nak req -k 1 --limit 5 ws://localhost:9700
```

## Relay features

- **EVENT**: validates event id (SHA-256) and signature (Schnorr/secp256k1), stores accepted events, rejects invalid ones with descriptive errors.
- **REQ**: returns matching stored events followed by EOSE, then pushes new matching events in real time. Supports all NIP-01 filter fields: `ids`, `authors`, `kinds`, `since`, `until`, `limit`, and `#<tag>`.
- **CLOSE**: terminates subscriptions.
- **NOTICE**: responds to malformed messages (invalid JSON, unknown types) without dropping the connection.
- **Duplicate detection**: duplicate events get `["OK", id, true, "duplicate: ..."]` and are not re-stored or re-broadcast.
- **Event kind policies**: regular, replaceable (keeps latest per pubkey+kind), ephemeral (broadcast only, not stored), and addressable (keeps latest per pubkey+kind+d tag). Undefined kinds are rejected.
- **SQL-based query filtering**: all filter fields resolve in SQL, including tag filters via an indexed `event_tags` table. No Python-side filtering for stored event queries.
- **Atomic storage operations**: replaceable and addressable event replacement (delete old + insert new) happens within a single transaction.

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for a description of how the packages and modules fit together.

## Project conventions

See [INSTRUCTIONS.md](INSTRUCTIONS.md) for the full development rules: TDD workflow, commit documentation, dependency management, and more.
