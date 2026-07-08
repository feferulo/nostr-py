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


class _DeadConnection:
    """Stands in for a subscriber whose connection dropped abruptly (client
    crash, network loss) but hasn't been cleaned out of _subscriptions yet —
    exactly the window between the socket dying and the per-connection
    handler's `finally: del self._subscriptions[websocket]` running. Any
    real websockets connection in that state raises ConnectionClosed(Error)
    from send(); reproducing that via an actual aborted socket is racy
    (cleanup can win the race before the test gets to publish), so this
    fakes just the one relevant behavior deterministically."""

    remote_address = ("stale", 0)

    async def send(self, data: str) -> None:
        raise websockets.exceptions.ConnectionClosedError(None, None)


@pytest.mark.asyncio
async def test_notify_subscribers_survives_a_stale_connection(make_relay_server):
    """_notify_subscribers runs inside _consume_broadcaster, a single
    background task shared by every connection. If one subscriber's send()
    raises (a stale, already-dead connection), that must not propagate and
    kill the task — every other still-open subscriber must keep receiving
    events."""
    broadcaster = LocalBroadcaster()
    server = make_relay_server(broadcaster=broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="after a stale subscriber", kind=1)

    async with server.run():
        # Inserted before the survivor connects, so dict iteration order
        # (insertion order) hits it first — the exact ordering that would
        # otherwise abort _notify_subscribers before it reaches anyone else.
        server._subscriptions[_DeadConnection()] = {"stale-sub": [{"kinds": [1]}]}

        async with websockets.connect(server.uri) as survivor:
            await survivor.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            eose = json.loads(await asyncio.wait_for(survivor.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            await broadcaster.publish(event)

            msg = json.loads(await asyncio.wait_for(survivor.recv(), timeout=2))
            assert msg == ["EVENT", "sub1", event]


@pytest.mark.asyncio
async def test_notify_subscribers_removes_a_stale_connection(make_relay_server):
    """Beyond just surviving a stale connection's failed send,
    _notify_subscribers should drop it from _subscriptions once discovered
    dead — otherwise every future published event retries the same doomed
    send and logs the same debug line again, until the per-connection
    handler's own (independent, recv-side) cleanup eventually catches up."""
    broadcaster = LocalBroadcaster()
    server = make_relay_server(broadcaster=broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="triggers cleanup", kind=1)

    dead = _DeadConnection()

    async with server.run():
        server._subscriptions[dead] = {"stale-sub": [{"kinds": [1]}]}

        async with websockets.connect(server.uri) as survivor:
            await survivor.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            await asyncio.wait_for(survivor.recv(), timeout=2)  # EOSE

            await broadcaster.publish(event)
            await asyncio.wait_for(survivor.recv(), timeout=2)  # EVENT

        assert dead not in server._subscriptions


@pytest.mark.asyncio
async def test_fanout_delivers_identical_event_to_multiple_subscribers(make_relay_server):
    """One published event matching several open subscriptions must reach
    every one of them, each wrapped in its own sub_id but carrying the
    identical event payload. Guards the fanout path where the event body
    is serialized once and reused across subscribers (rather than
    re-serialized per subscriber): the reuse must not corrupt or mix up
    which sub_id each client sees."""
    broadcaster = LocalBroadcaster()
    server = make_relay_server(broadcaster=broadcaster)

    sk = PrivateKey()
    event = make_event(sk, content="one event, many subscribers", kind=1)

    async with server.run():
        async with websockets.connect(server.uri) as sub_a, \
                websockets.connect(server.uri) as sub_b:
            await sub_a.send(json.dumps(["REQ", "a", {"kinds": [1]}]))
            await sub_b.send(json.dumps(["REQ", "b", {"kinds": [1]}]))
            assert json.loads(await asyncio.wait_for(sub_a.recv(), timeout=2)) == ["EOSE", "a"]
            assert json.loads(await asyncio.wait_for(sub_b.recv(), timeout=2)) == ["EOSE", "b"]

            await broadcaster.publish(event)

            msg_a = json.loads(await asyncio.wait_for(sub_a.recv(), timeout=2))
            msg_b = json.loads(await asyncio.wait_for(sub_b.recv(), timeout=2))
            assert msg_a == ["EVENT", "a", event]
            assert msg_b == ["EVENT", "b", event]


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
