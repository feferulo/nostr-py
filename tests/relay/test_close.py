import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from relay.server import RelayServer
from tests.relay.test_event import make_event


@pytest.mark.asyncio
async def test_close_stops_subscription():
    """
    NIP-01: A client sends ["CLOSE", <sub_id>] to terminate a subscription.
    After CLOSE, new events matching the old subscription's filters should
    not be pushed to that client.
    """
    sk = PrivateKey()

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as subscriber, \
                   websockets.connect(server.uri) as publisher:
            # Open subscription for kind 1
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            # Close the subscription
            await subscriber.send(json.dumps(["CLOSE", "sub1"]))

            # Publish a matching event
            event = make_event(sk, content="after close", kind=1)
            await publisher.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(publisher.recv(), timeout=2))
            assert ok[2] is True

            # Subscriber should NOT receive anything
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(subscriber.recv(), timeout=0.5)
