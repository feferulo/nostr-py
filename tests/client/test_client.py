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

            event = await asyncio.wait_for(subscriber.next_event("sub1"), timeout=2)
            assert event["content"] == "hello subscriber"


@pytest.mark.asyncio
async def test_client_next_event_is_scoped_to_subscription():
    """
    With two concurrent subscriptions, next_event(sub_id) returns only
    events that arrived under that subscription id — not events that
    matched a different REQ on the same connection.

    NIP-01 EVENT messages carry the subscription_id they belong to;
    the client must honour it when demultiplexing.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as subscriber, \
                   NostrClient(server.uri) as publisher:
            await subscriber.subscribe("notes", {"kinds": [1]})
            await subscriber.subscribe("dms", {"kinds": [4]})

            ok = await publisher.publish("a kind-1 note", kind=1)
            assert ok[2] is True
            ok = await publisher.publish("a kind-4 dm", kind=4)
            assert ok[2] is True

            dm = await asyncio.wait_for(subscriber.next_event("dms"), timeout=2)
            assert dm["content"] == "a kind-4 dm"
            assert dm["kind"] == 4

            note = await asyncio.wait_for(subscriber.next_event("notes"), timeout=2)
            assert note["content"] == "a kind-1 note"
            assert note["kind"] == 1


@pytest.mark.asyncio
async def test_client_unsubscribes():
    """
    After calling close, the client should no longer receive events
    matching the old subscription.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as subscriber, \
                   NostrClient(server.uri) as publisher:
            await subscriber.subscribe("sub1", {"kinds": [1]})
            await subscriber.close("sub1")

            ok = await publisher.publish("after close")
            assert ok[2] is True

            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(subscriber.next_event("sub1"), timeout=0.5)
