import asyncio
import json

import pytest
import websockets


@pytest.mark.asyncio
async def test_unknown_message_type_returns_notice(relay_server):
    """
    NIP-01: The relay should send a NOTICE for message types it does
    not recognize.
    """
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["UNKNOWN", "something"]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg[0] == "NOTICE"
            assert "unknown" in msg[1].lower() or "unrecognized" in msg[1].lower()


@pytest.mark.asyncio
async def test_invalid_json_returns_notice(relay_server):
    """
    The relay should send a NOTICE when it receives a message that is
    not valid JSON, rather than closing the connection.
    """
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send("this is not json{{{")
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg[0] == "NOTICE"


@pytest.mark.asyncio
async def test_connection_survives_malformed_message(relay_server):
    """
    A malformed message should not kill the connection. The client should
    be able to continue sending valid messages afterward.
    """
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            # Send garbage
            await ws.send("not json")
            notice = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert notice[0] == "NOTICE"

            # Connection should still work
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]
