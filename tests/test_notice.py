import asyncio
import json

import pytest
import websockets

from relay.server import RelayServer


@pytest.mark.asyncio
async def test_unknown_message_type_returns_notice():
    """
    NIP-01: The relay should send a NOTICE for message types it does
    not recognize.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["UNKNOWN", "something"]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg[0] == "NOTICE"
            assert "unknown" in msg[1].lower() or "unrecognized" in msg[1].lower()


@pytest.mark.asyncio
async def test_invalid_json_returns_notice():
    """
    The relay should send a NOTICE when it receives a message that is
    not valid JSON, rather than closing the connection.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send("this is not json{{{")
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg[0] == "NOTICE"


@pytest.mark.asyncio
async def test_connection_survives_malformed_message():
    """
    A malformed message should not kill the connection. The client should
    be able to continue sending valid messages afterward.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            # Send garbage
            await ws.send("not json")
            notice = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert notice[0] == "NOTICE"

            # Connection should still work
            await ws.send(json.dumps(["REQ", "sub1", {}]))
            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]
