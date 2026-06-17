import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from relay.server import RelayServer
from tests.test_event import make_event


@pytest.mark.asyncio
async def test_duplicate_event_returns_ok_with_duplicate_prefix():
    """
    NIP-01: Sending the same event twice should return
    ["OK", <id>, true, "duplicate: ..."] the second time, and the
    event should not be stored twice.
    """
    sk = PrivateKey()
    event = make_event(sk)

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            # First send — accepted
            await ws.send(json.dumps(["EVENT", event]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1 == ["OK", event["id"], True, ""]

            # Second send — duplicate
            await ws.send(json.dumps(["EVENT", event]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[0] == "OK"
            assert ok2[1] == event["id"]
            assert ok2[2] is True
            assert ok2[3].startswith("duplicate:")

            # REQ should return only one copy
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            events_received = []
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                events_received.append(msg[2])
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg == ["EOSE", "sub1"]
            assert len(events_received) == 1
