import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.asyncio
async def test_event_missing_id_returns_notice(relay_server):
    """
    NIP-01: An event missing the 'id' field cannot receive a proper OK
    response (which requires the event id). The relay sends a NOTICE.
    """
    sk = PrivateKey()
    event = make_event(sk)
    del event["id"]

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "NOTICE"


@pytest.mark.parametrize("field", ["pubkey", "created_at", "kind", "tags", "content", "sig"])
@pytest.mark.asyncio
async def test_event_missing_field_returns_ok_false(relay_server, field):
    """
    NIP-01: Events must have all 7 fields. A missing field (other than
    id, which gets a NOTICE) should be rejected with OK false.
    """
    sk = PrivateKey()
    event = make_event(sk)
    del event[field]

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "OK"
            assert msg[2] is False
            assert msg[3].startswith("invalid:")
