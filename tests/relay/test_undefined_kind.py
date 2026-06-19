import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.parametrize("kind", [45, 999, 40000, 65535])
@pytest.mark.asyncio
async def test_undefined_kind_rejected(relay_server, kind):
    """
    Events with kinds outside NIP-01 defined ranges should be rejected
    with an OK false response.
    """
    sk = PrivateKey()
    event = make_event(sk, content="undefined", kind=kind)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "OK"
            assert msg[1] == event["id"]
            assert msg[2] is False
            assert msg[3].startswith("invalid:")
