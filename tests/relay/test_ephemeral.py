import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.parametrize("kind", [20000, 29999])
@pytest.mark.asyncio
async def test_ephemeral_event_not_stored(relay_server, kind):
    """
    NIP-01: For kinds 20000-29999, "events are ephemeral, which means
    they are not expected to be stored by relays."

    After publishing an ephemeral event, a REQ should not return it.
    """
    sk = PrivateKey()
    event = make_event(sk, content="ephemeral", kind=kind)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [kind]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_ephemeral_event_broadcast_to_subscribers(relay_server):
    """
    NIP-01: Ephemeral events should still be pushed to matching
    subscriptions in real time, even though they are not stored.
    """
    sk = PrivateKey()
    event = make_event(sk, content="ephemeral broadcast", kind=20000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as subscriber, \
                   websockets.connect(relay_server.uri) as publisher:
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [20000]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            await publisher.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(publisher.recv(), timeout=2))
            assert ok[2] is True

            msg = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == event["id"]
