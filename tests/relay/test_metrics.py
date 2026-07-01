import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event
from relay.metrics import QUERY_TIME, REQ_TIME


def _query_count() -> float:
    for metric in QUERY_TIME.collect():
        for sample in metric.samples:
            if sample.name == "relay_query_seconds_count":
                return sample.value
    return 0.0


def _req_count() -> float:
    for metric in REQ_TIME.collect():
        for sample in metric.samples:
            if sample.name == "relay_req_seconds_count":
                return sample.value
    return 0.0


@pytest.mark.asyncio
async def test_query_time_observed_on_valid_req(relay_server):
    """QUERY_TIME histogram is observed once for each valid REQ message."""
    sk = PrivateKey()
    event = make_event(sk)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            await asyncio.wait_for(ws.recv(), timeout=2)

            before = _query_count()
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            # Drain EVENT + EOSE
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg == ["EOSE", "sub1"]

            assert _query_count() == before + 1


@pytest.mark.asyncio
async def test_query_time_observed_once_per_req(relay_server):
    """Each REQ adds exactly one observation, regardless of how many events match."""
    sk = PrivateKey()
    events = [make_event(sk, content=str(i)) for i in range(3)]

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            for ev in events:
                await ws.send(json.dumps(["EVENT", ev]))
                await asyncio.wait_for(ws.recv(), timeout=2)

            before = _query_count()

            for i in range(3):
                await ws.send(json.dumps(["REQ", f"sub{i}", {}]))
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                while msg[0] == "EVENT":
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert _query_count() == before + 3


@pytest.mark.asyncio
async def test_query_time_not_observed_on_invalid_req(relay_server):
    """QUERY_TIME is not observed when a REQ fails validation — no query reaches storage."""
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            before = _query_count()

            # Invalid: subscription id longer than 64 characters
            bad_id = "x" * 65
            await ws.send(json.dumps(["REQ", bad_id, {}]))
            response = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert response[0] == "CLOSED"

            assert _query_count() == before


@pytest.mark.asyncio
async def test_req_time_observed_on_valid_req(relay_server):
    """REQ_TIME histogram is observed once for each valid REQ, covering the full
    path from receipt through EOSE — not just the storage query."""
    sk = PrivateKey()
    event = make_event(sk)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            await asyncio.wait_for(ws.recv(), timeout=2)

            before = _req_count()
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg == ["EOSE", "sub1"]

            assert _req_count() == before + 1


@pytest.mark.asyncio
async def test_req_time_not_observed_on_invalid_req(relay_server):
    """REQ_TIME is not observed when a REQ fails validation."""
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            before = _req_count()

            bad_id = "x" * 65
            await ws.send(json.dumps(["REQ", bad_id, {}]))
            response = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert response[0] == "CLOSED"

            assert _req_count() == before
