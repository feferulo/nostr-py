import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event
from relay.metrics import EVENTS_WRITTEN


@pytest.mark.asyncio
async def test_events_written_increments_for_regular(relay_server):
    """Publishing a valid regular event should increment the counter."""
    sk = PrivateKey()
    event = make_event(sk, content="metric test", kind=1)

    before = EVENTS_WRITTEN._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before + 1


@pytest.mark.asyncio
async def test_events_written_not_incremented_for_ephemeral(relay_server):
    """Ephemeral events are not stored, so the counter should not increment."""
    sk = PrivateKey()
    event = make_event(sk, content="ephemeral", kind=20000)

    before = EVENTS_WRITTEN._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before


@pytest.mark.asyncio
async def test_events_written_increments_for_first_replaceable(relay_server):
    """A replaceable event with no prior event to replace should increment."""
    sk = PrivateKey()
    event = make_event(sk, content="first", kind=0, created_at=1000)

    before = EVENTS_WRITTEN._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before + 1


@pytest.mark.asyncio
async def test_events_written_increments_for_first_addressable(relay_server):
    """An addressable event with no prior event to replace should increment."""
    sk = PrivateKey()
    event = make_event(sk, content="first", kind=30000, created_at=1000, tags=[["d", "x"]])

    before = EVENTS_WRITTEN._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before + 1


@pytest.mark.asyncio
async def test_events_written_increments_for_replacement(relay_server):
    """Replacing a replaceable event is a write operation and should increment."""
    sk = PrivateKey()
    old = make_event(sk, content="old", kind=0, created_at=1000)
    new = make_event(sk, content="new", kind=0, created_at=2000)

    before = EVENTS_WRITTEN._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", old]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            await ws.send(json.dumps(["EVENT", new]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before + 2


@pytest.mark.asyncio
async def test_events_written_not_incremented_when_discarded(relay_server):
    """A replaceable event that is older than the existing one should not
    increment the counter -- nothing was written."""
    sk = PrivateKey()
    new = make_event(sk, content="new", kind=0, created_at=2000)
    old = make_event(sk, content="old", kind=0, created_at=1000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", new]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            before = EVENTS_WRITTEN._value.get()

            await ws.send(json.dumps(["EVENT", old]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before


@pytest.mark.asyncio
async def test_events_written_not_incremented_when_addressable_discarded(relay_server):
    """An addressable event that is older than the existing one should not
    increment the counter -- nothing was written."""
    sk = PrivateKey()
    new = make_event(sk, content="new", kind=30000, created_at=2000, tags=[["d", "x"]])
    old = make_event(sk, content="old", kind=30000, created_at=1000, tags=[["d", "x"]])

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", new]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            before = EVENTS_WRITTEN._value.get()

            await ws.send(json.dumps(["EVENT", old]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before


@pytest.mark.asyncio
async def test_events_written_not_incremented_when_same_timestamp_higher_id(relay_server):
    """When two replaceable events have the same timestamp, the one with
    the higher id is discarded -- nothing was written."""
    sk = PrivateKey()
    events = [make_event(sk, content=f"msg{i}", kind=0, created_at=1000) for i in range(20)]
    by_id = sorted(events, key=lambda e: e["id"])
    low_id = by_id[0]
    high_id = by_id[-1]

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", low_id]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            before = EVENTS_WRITTEN._value.get()

            await ws.send(json.dumps(["EVENT", high_id]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_WRITTEN._value.get() == before
