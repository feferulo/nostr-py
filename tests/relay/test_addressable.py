import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.parametrize("kind", [30000, 39999])
@pytest.mark.asyncio
async def test_addressable_event_replaces_same_pubkey_kind_and_d_tag(relay_server, kind):
    """
    NIP-01: For addressable events (kinds 30000-39999), "for each
    combination of kind, pubkey and the d tag value, only the latest
    event MUST be stored by relays, older versions MAY be discarded."
    """
    sk = PrivateKey()
    old = make_event(sk, content="old", kind=kind, created_at=1000, tags=[["d", "my-id"]])
    new = make_event(sk, content="new", kind=kind, created_at=2000, tags=[["d", "my-id"]])

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", old]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", new]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [kind]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == new["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_addressable_different_d_tags_coexist(relay_server):
    """
    NIP-01: Addressable events with different d tag values are distinct
    and should both be stored.
    """
    sk = PrivateKey()
    event_a = make_event(sk, content="a", kind=30000, created_at=1000, tags=[["d", "aaa"]])
    event_b = make_event(sk, content="b", kind=30000, created_at=1000, tags=[["d", "bbb"]])

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event_a]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", event_b]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [30000]}]))
            ids = []
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                ids.append(msg[2]["id"])
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg == ["EOSE", "sub1"]
            assert set(ids) == {event_a["id"], event_b["id"]}


@pytest.mark.asyncio
async def test_addressable_no_d_tag_replaces_empty_d_tag(relay_server):
    """
    NIP-01: Addressable events are keyed by kind+pubkey+d tag value.
    An event with no d tag and an event with ["d", ""] should be treated
    as the same addressable identity (both have an empty d tag value).
    """
    sk = PrivateKey()
    with_empty_d = make_event(sk, content="empty d", kind=30000, created_at=1000, tags=[["d", ""]])
    without_d = make_event(sk, content="no d", kind=30000, created_at=2000, tags=[])

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", with_empty_d]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", without_d]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [30000]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == without_d["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_addressable_keeps_newer_not_older(relay_server):
    """
    NIP-01: If an older addressable event arrives after a newer one with
    the same key, the newer one should still be the only one stored.
    """
    sk = PrivateKey()
    new = make_event(sk, content="new", kind=30000, created_at=2000, tags=[["d", "x"]])
    old = make_event(sk, content="old", kind=30000, created_at=1000, tags=[["d", "x"]])

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", new]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", old]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [30000]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == new["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]
