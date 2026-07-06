import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event
from relay.broadcaster import LocalBroadcaster


class FakeBroadcaster:
    """Records every event it's asked to publish. subscribe() returns a
    subscription that never yields anything — these tests only check
    what gets published, not delivery (delivery is covered separately
    against the real LocalBroadcaster)."""

    def __init__(self):
        self.published: list[dict] = []
        self._queue: "asyncio.Queue[dict]" = asyncio.Queue()

    async def publish(self, event: dict) -> None:
        self.published.append(event)

    async def subscribe(self):
        return _NeverYields(self._queue)


class _NeverYields:
    def __init__(self, queue):
        self._queue = queue

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self._queue.get()


@pytest.mark.asyncio
async def test_ephemeral_event_is_published_via_broadcaster(make_relay_server):
    """Ephemeral events go through the broadcaster instead of a direct
    _notify_subscribers call, so cross-process fanout works for them too."""
    fake_broadcaster = FakeBroadcaster()
    server = make_relay_server(broadcaster=fake_broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="ephemeral", kind=20000)

    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            await asyncio.wait_for(ws.recv(), timeout=2)

    assert fake_broadcaster.published == [event]


@pytest.mark.asyncio
async def test_stored_event_is_published_via_broadcaster(make_relay_server):
    """A genuinely new (non-duplicate) event gets published once stored,
    using the real default write_submitter so `stored` is True."""
    fake_broadcaster = FakeBroadcaster()
    server = make_relay_server(broadcaster=fake_broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="hello", kind=1)

    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            await asyncio.wait_for(ws.recv(), timeout=2)

    assert fake_broadcaster.published == [event]


@pytest.mark.asyncio
async def test_duplicate_event_is_not_published(make_relay_server):
    """A duplicate (stored: False) must not be re-published — matches
    today's "duplicates are not re-broadcast" behavior."""
    fake_broadcaster = FakeBroadcaster()
    server = make_relay_server(broadcaster=fake_broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="hello", kind=1)

    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            await asyncio.wait_for(ws.recv(), timeout=2)
            await ws.send(json.dumps(["EVENT", event]))
            await asyncio.wait_for(ws.recv(), timeout=2)

    assert fake_broadcaster.published == [event]


@pytest.mark.asyncio
async def test_broadcaster_events_are_delivered_to_local_subscribers(make_relay_server):
    """Proves RelayServer runs a background task consuming its
    broadcaster's subscription and delivering matches to locally
    connected clients — not just that publish() gets called on write.
    Publishing directly via the externally-held broadcaster reference
    simulates an event arriving from elsewhere, without needing a second
    real process (which LocalBroadcaster can't support anyway)."""
    broadcaster = LocalBroadcaster()
    server = make_relay_server(broadcaster=broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="from elsewhere", kind=1)

    async with server.run():
        async with websockets.connect(server.uri) as subscriber:
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            await broadcaster.publish(event)

            msg = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert msg == ["EVENT", "sub1", event]
