import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.asyncio
async def test_events_survive_server_restart(make_relay_server):
    """
    Events stored by the relay must be available after the server is
    stopped and started again.
    """
    sk = PrivateKey()
    event = make_event(sk, content="persist me", kind=1)

    # First server instance: publish an event
    server1 = make_relay_server()
    async with server1.run():
        async with websockets.connect(server1.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    # Second server instance: the event should still be queryable
    server2 = make_relay_server()
    async with server2.run():
        async with websockets.connect(server2.uri) as ws:
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == event["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]
