import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from relay.server import RelayServer
from tests.test_event import make_event


@pytest.mark.asyncio
async def test_new_event_pushed_to_matching_subscription():
    """
    NIP-01: After sending stored events and EOSE, the relay continues to
    send new events that match the subscription's filters in real time.
    """
    sk = PrivateKey()

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as subscriber, \
                   websockets.connect(server.uri) as publisher:
            # Subscriber opens a subscription for kind 1
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            # Publisher sends a matching event
            event = make_event(sk, content="live event", kind=1)
            await publisher.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(publisher.recv(), timeout=2))
            assert ok[2] is True

            # Subscriber should receive the event in real time
            msg = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[1] == "sub1"
            assert msg[2]["id"] == event["id"]
