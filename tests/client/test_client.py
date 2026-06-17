import asyncio

import pytest

from client.client import NostrClient
from relay.server import RelayServer


@pytest.mark.asyncio
async def test_client_connects_to_relay():
    """
    The most basic client contract: it can connect to a relay and
    disconnect cleanly.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as client:
            assert client.connected


@pytest.mark.asyncio
async def test_client_publishes_event():
    """
    The client builds a signed event and publishes it to the relay,
    receiving ["OK", <id>, true, ""] back.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as client:
            ok = await client.publish("hello from client")
            assert ok[2] is True
            assert ok[3] == ""


@pytest.mark.asyncio
async def test_client_subscribes_and_receives_event():
    """
    The client subscribes to events, then another client publishes one.
    The subscriber receives it via the subscription.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as subscriber, \
                   NostrClient(server.uri) as publisher:
            await subscriber.subscribe("sub1", {"kinds": [1]})

            ok = await publisher.publish("hello subscriber")
            assert ok[2] is True

            event = await asyncio.wait_for(subscriber.next_event(), timeout=2)
            assert event["content"] == "hello subscriber"
