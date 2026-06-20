import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event
from relay.metrics import EVENTS_STORED


@pytest.mark.asyncio
async def test_events_stored_counter_increments(relay_server):
    """Publishing a valid regular event should increment the events_stored counter."""
    sk = PrivateKey()
    event = make_event(sk, content="metric test", kind=1)

    before = EVENTS_STORED._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_STORED._value.get() == before + 1


@pytest.mark.asyncio
async def test_events_stored_not_incremented_for_ephemeral(relay_server):
    """Ephemeral events are not stored, so the counter should not increment."""
    sk = PrivateKey()
    event = make_event(sk, content="ephemeral", kind=20000)

    before = EVENTS_STORED._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_STORED._value.get() == before


@pytest.mark.asyncio
async def test_events_stored_increments_for_first_replaceable(relay_server):
    """A replaceable event with no prior event to replace should increment."""
    sk = PrivateKey()
    event = make_event(sk, content="first", kind=0, created_at=1000)

    before = EVENTS_STORED._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_STORED._value.get() == before + 1


@pytest.mark.asyncio
async def test_events_stored_increments_for_first_addressable(relay_server):
    """An addressable event with no prior event to replace should increment."""
    sk = PrivateKey()
    event = make_event(sk, content="first", kind=30000, created_at=1000, tags=[["d", "x"]])

    before = EVENTS_STORED._value.get()

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_STORED._value.get() == before + 1


@pytest.mark.asyncio
async def test_events_stored_not_incremented_for_replacement(relay_server):
    """Replacing a replaceable event should not increment the counter
    (one deleted, one inserted -- net zero)."""
    sk = PrivateKey()
    old = make_event(sk, content="old", kind=0, created_at=1000)
    new = make_event(sk, content="new", kind=0, created_at=2000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", old]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            before = EVENTS_STORED._value.get()

            await ws.send(json.dumps(["EVENT", new]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_STORED._value.get() == before


@pytest.mark.asyncio
async def test_events_stored_not_incremented_when_discarded(relay_server):
    """A replaceable event that is older than the existing one should not
    increment the counter."""
    sk = PrivateKey()
    new = make_event(sk, content="new", kind=0, created_at=2000)
    old = make_event(sk, content="old", kind=0, created_at=1000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", new]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            before = EVENTS_STORED._value.get()

            await ws.send(json.dumps(["EVENT", old]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

    assert EVENTS_STORED._value.get() == before
