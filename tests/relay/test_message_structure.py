import asyncio
import json

import pytest
import websockets


@pytest.mark.parametrize("message", [
    ["EVENT"],
    ["REQ"],
    ["REQ", "sub1"],
    ["CLOSE"],
])
@pytest.mark.asyncio
async def test_message_with_missing_elements_returns_notice(relay_server, message):
    """
    NIP-01: Client messages must have the correct number of elements.
    EVENT needs 2, REQ needs at least 3, CLOSE needs 2. Messages with
    too few elements should get a NOTICE, not crash the connection.
    """
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(message))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "NOTICE"

            # Connection should survive
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]
