import asyncio
import json

import pytest

from client.client import NostrClient
from relay.server import RelayServer


class _DelayedReqTransport:
    """Test-only transport wrapper: writes REQ <delayed_sub_id> to the
    socket immediately (so the relay answers it right away) but holds
    up the coroutine that sent it before it can call recv() again.

    This models ordinary network jitter -- on a real connection, a
    coroutine resuming after its own write is not guaranteed to be the
    next one scheduled to read. A fast loopback hides that jitter, so
    without this, subscribe()'s own coroutine always wins the race to
    read back its own reply, masking the bug below."""

    def __init__(self, ws, delayed_sub_id, delay):
        self._ws = ws
        self._delayed_sub_id = delayed_sub_id
        self._delay = delay

    async def send(self, raw):
        await self._ws.send(raw)
        if json.loads(raw)[1] == self._delayed_sub_id:
            await asyncio.sleep(self._delay)

    async def recv(self):
        return await self._ws.recv()

    async def close(self):
        await self._ws.close()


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
async def test_concurrent_subscribes_both_reach_their_own_eose():
    """
    NIP-01: a relay answers each REQ with its own EOSE for that
    subscription id. If two REQs are outstanding on one connection,
    every subscribe() call must observe its own EOSE and return.

    subscribe() currently reads directly off the shared socket via
    self._ws.recv() whenever it needs more data. websockets forbids two
    coroutines from having a recv() in flight at once, so whichever
    concurrent subscribe() call isn't holding the read either crashes
    with ConcurrencyError, or -- if the other call's drain loop reads
    past that EOSE first, since only EVENT frames get demultiplexed and
    a non-matching EOSE is silently discarded -- never sees its own
    EOSE at all and hangs forever, because relays aren't required to
    resend it.

    Bounded with wait_for so the hang manifestation fails the test
    instead of blocking the suite.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as subscriber:
            results = await asyncio.wait_for(
                asyncio.gather(
                    subscriber.subscribe("a", {"kinds": [1]}),
                    subscriber.subscribe("b", {"kinds": [2]}),
                    return_exceptions=True,
                ),
                timeout=5,
            )
            assert results == [None, None], results


@pytest.mark.asyncio
async def test_concurrent_subscribe_does_not_lose_the_other_ones_eose():
    """
    Sharper reproduction of the same defect as
    test_concurrent_subscribes_both_reach_their_own_eose, isolating the
    silent-loss manifestation specifically (as opposed to
    ConcurrencyError): subscribe("b")'s REQ is answered by the relay
    while subscribe("a") is the one actively draining the socket.
    subscribe("a") reads EOSE "b" first, discards it because it only
    matches EOSE frames against its own sub_id, and returns cleanly
    once it later finds EOSE "a". subscribe("b") then calls recv() for
    the first time -- with no contention, since "a" already finished --
    and blocks forever: the one frame it needed already went by, and
    NIP-01 does not require a relay to resend EOSE.

    _DelayedReqTransport forces this interleaving deterministically
    (see its docstring) instead of relying on scheduler timing luck.

    Both subscribe() calls must still complete -- bounded with wait_for
    so the hang fails the test instead of blocking the suite.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as subscriber:
            subscriber._ws = _DelayedReqTransport(subscriber._ws, "b", 0.3)

            results = await asyncio.wait_for(
                asyncio.gather(
                    subscriber.subscribe("b", {"kinds": [2]}),
                    subscriber.subscribe("a", {"kinds": [1]}),
                    return_exceptions=True,
                ),
                timeout=1.5,
            )
            assert results == [None, None], results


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
