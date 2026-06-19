import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.asyncio
async def test_replaceable_event_keeps_newer_not_older(relay_server):
    """
    NIP-01: Only the latest replaceable event is kept. If an older event
    arrives after a newer one, the newer one should still be the only one
    stored.
    """
    sk = PrivateKey()
    new_event = make_event(sk, content="new", kind=0, created_at=2000)
    old_event = make_event(sk, content="old", kind=0, created_at=1000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            # Publish the newer event first
            await ws.send(json.dumps(["EVENT", new_event]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            # Publish the older event second
            await ws.send(json.dumps(["EVENT", old_event]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Only the newer event should be returned
            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [0]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == new_event["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_replaceable_event_same_timestamp_keeps_lowest_id(relay_server):
    """
    NIP-01: "In case of replaceable events with the same timestamp, the
    event with the lowest id (first in lexical order) should be retained,
    and the other discarded."
    """
    sk = PrivateKey()
    events = [make_event(sk, content=f"msg{i}", kind=0, created_at=1000) for i in range(20)]
    by_id = sorted(events, key=lambda e: e["id"])
    lowest_id_event = by_id[0]
    higher_id_event = by_id[-1]

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", higher_id_event]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", lowest_id_event]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [0]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == lowest_id_event["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]


@pytest.mark.parametrize("kind", [0, 3, 10000, 19999])
@pytest.mark.asyncio
async def test_replaceable_event_replaces_older_same_pubkey_and_kind(relay_server, kind):
    """
    NIP-01: For replaceable events (kind 0, 3, 10000-19999), "for each
    combination of pubkey and kind, only the latest event MUST be stored
    by relays, older versions MAY be discarded."
    """
    sk = PrivateKey()
    old_event = make_event(sk, content="old", kind=kind, created_at=1000)
    new_event = make_event(sk, content="new", kind=kind, created_at=2000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", old_event]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", new_event]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [kind]}]))

            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == new_event["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]
