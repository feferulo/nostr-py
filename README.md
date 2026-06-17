# nostr-relay

A NIP-01 Nostr relay and client implementation, built test-first in Python.

## What is this

A from-scratch implementation of the [Nostr](https://github.com/nostr-protocol/nostr) base protocol ([NIP-01](https://github.com/nostr-protocol/nips/blob/master/01.md)), developed using strict TDD. The project includes three packages:

- **`nostr/`** -- shared protocol primitives (event building, id computation, Schnorr signing/verification).
- **`relay/`** -- a WebSocket relay server that accepts events, validates them, stores them in memory, and serves them to subscribers.
- **`client/`** -- a minimal client that connects to a relay, publishes events, subscribes, and receives events.

## Requirements

- Python >= 3.12
- [uv](https://docs.astral.sh/uv/) for dependency management

## Setup

```bash
uv sync
```

## Running tests

```bash
uv run pytest tests/ -v
```

## Starting the relay

```python
import asyncio
from relay.server import RelayServer

async def main():
    server = RelayServer(host="localhost", port=9700)
    async with server.run():
        print(f"Relay running at {server.uri}")
        await asyncio.Future()

asyncio.run(main())
```

Or as a one-liner:

```bash
uv run python -c "
import asyncio
from relay.server import RelayServer

async def main():
    server = RelayServer(host='localhost', port=9700)
    async with server.run():
        print(f'Relay running at {server.uri}')
        await asyncio.Future()

asyncio.run(main())
"
```

## Using the client

```python
import asyncio
from client.client import NostrClient

async def main():
    async with NostrClient("ws://localhost:9700") as client:
        ok = await client.publish("hello nostr")
        print(ok)  # ["OK", "<event_id>", true, ""]

        await client.subscribe("my-sub", {"kinds": [1]})
        event = await client.next_event()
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

## Project conventions

See [INSTRUCTIONS.md](INSTRUCTIONS.md) for the full development rules: TDD workflow, commit documentation, dependency management, and more.
