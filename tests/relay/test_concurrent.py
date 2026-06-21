import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


async def publish_events(uri: str, events: list[dict]) -> list:
    """Connect, publish all events, return OK responses."""
    responses = []
    async with websockets.connect(uri) as ws:
        for event in events:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=5)
            responses.append(json.loads(raw))
    return responses


@pytest.mark.asyncio
async def test_concurrent_writers_all_events_accepted(relay_server):
    """Multiple concurrent clients publishing simultaneously should all
    receive OK responses with no errors or lost events."""
    num_clients = 10
    events_per_client = 10

    clients = []
    for _ in range(num_clients):
        sk = PrivateKey()
        events = [make_event(sk, content=f"msg {i}", kind=1) for i in range(events_per_client)]
        clients.append(events)

    async with relay_server.run():
        tasks = [publish_events(relay_server.uri, events) for events in clients]
        all_responses = await asyncio.gather(*tasks)

        for responses in all_responses:
            assert len(responses) == events_per_client
            for r in responses:
                assert r[0] == "OK"
                assert r[2] is True

        all_ids = {e["id"] for events in clients for e in events}

        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["REQ", "verify", {}]))
            stored_ids = set()
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=5)
                msg = json.loads(raw)
                if msg[0] == "EOSE":
                    break
                stored_ids.add(msg[2]["id"])

        assert stored_ids == all_ids
