import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from relay.server import RelayServer
from tests.test_event import make_event


@pytest.mark.asyncio
async def test_req_returns_stored_event_and_eose():
    """
    NIP-01: When a client sends ["REQ", <sub_id>, <filter>], the relay
    returns stored events matching the filter as ["EVENT", <sub_id>, <event>],
    followed by ["EOSE", <sub_id>] to signal end of stored events.

    Simplest case: one stored event, empty filter (matches everything).
    """
    sk = PrivateKey()
    event = make_event(sk)

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            # Publish an event
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            # Request all events
            await ws.send(json.dumps(["REQ", "sub1", {}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_kind():
    """
    NIP-01: A filter with "kinds" returns only events whose kind is in the list.
    "All conditions of a filter that are specified must match for an event
    for it to pass the filter."
    """
    sk = PrivateKey()
    event_kind1 = make_event(sk, content="kind 1", kind=1)
    event_kind2 = make_event(sk, content="kind 2", kind=2)

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            # Publish both events
            await ws.send(json.dumps(["EVENT", event_kind1]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", event_kind2]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only kind 2
            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [2]}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event_kind2["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_ids():
    """
    NIP-01: A filter with "ids" returns only events whose id is in the list.
    """
    sk = PrivateKey()
    event_a = make_event(sk, content="aaa")
    event_b = make_event(sk, content="bbb")

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            await ws.send(json.dumps(["EVENT", event_a]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", event_b]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only event_b by id
            await ws.send(json.dumps(["REQ", "sub1", {"ids": [event_b["id"]]}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event_b["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]
