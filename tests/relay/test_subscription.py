import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from relay.server import RelayServer
from tests.relay.test_event import make_event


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


@pytest.mark.asyncio
async def test_req_with_same_sub_id_replaces_subscription():
    """
    NIP-01: Sending a REQ with an already-used subscription id should
    replace the previous subscription's filters, not create a duplicate.
    """
    sk = PrivateKey()

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as subscriber, \
                   websockets.connect(server.uri) as publisher:
            # Subscribe to kind 1
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            # Replace with kind 2
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [2]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            # Publish a kind 1 event — should NOT be received
            event_k1 = make_event(sk, content="kind 1", kind=1)
            await publisher.send(json.dumps(["EVENT", event_k1]))
            ok1 = json.loads(await asyncio.wait_for(publisher.recv(), timeout=2))
            assert ok1[2] is True

            # Publish a kind 2 event — should be received
            event_k2 = make_event(sk, content="kind 2", kind=2)
            await publisher.send(json.dumps(["EVENT", event_k2]))
            ok2 = json.loads(await asyncio.wait_for(publisher.recv(), timeout=2))
            assert ok2[2] is True

            msg = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[1] == "sub1"
            assert msg[2]["id"] == event_k2["id"]
