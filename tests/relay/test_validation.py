import asyncio
import json

import pytest
import websockets

from relay.server import RelayServer


@pytest.mark.asyncio
async def test_req_rejects_empty_subscription_id():
    """
    NIP-01: "<subscription_id> is an arbitrary, non-empty string of max
    length 64 chars." An empty sub_id should be refused with CLOSED.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["REQ", "", {}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "CLOSED"
            assert msg[1] == ""
            assert msg[2].startswith("invalid:")


@pytest.mark.asyncio
async def test_req_rejects_subscription_id_too_long():
    """
    NIP-01: "<subscription_id> is an arbitrary, non-empty string of max
    length 64 chars." A sub_id longer than 64 chars should be refused
    with CLOSED.
    """
    long_id = "x" * 65
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["REQ", long_id, {}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "CLOSED"
            assert msg[1] == long_id
            assert msg[2].startswith("invalid:")


@pytest.mark.asyncio
async def test_req_rejects_ids_filter_not_64_char_hex():
    """
    NIP-01: "The ids, authors, #e and #p filter lists MUST contain
    exact 64-character lowercase hex values."
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["REQ", "sub1", {"ids": ["tooshort"]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "CLOSED"
            assert msg[1] == "sub1"
            assert msg[2].startswith("invalid:")


@pytest.mark.asyncio
async def test_req_rejects_authors_filter_not_64_char_hex():
    """
    NIP-01: "The ids, authors, #e and #p filter lists MUST contain
    exact 64-character lowercase hex values."
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            # Uppercase hex — not lowercase
            await ws.send(json.dumps(["REQ", "sub1", {"authors": ["AA" * 32]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "CLOSED"
            assert msg[1] == "sub1"
            assert msg[2].startswith("invalid:")


@pytest.mark.asyncio
async def test_req_rejects_tag_e_filter_not_64_char_hex():
    """
    NIP-01: "The ids, authors, #e and #p filter lists MUST contain
    exact 64-character lowercase hex values."
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["REQ", "sub1", {"#e": ["not-hex"]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "CLOSED"
            assert msg[1] == "sub1"
            assert msg[2].startswith("invalid:")


@pytest.mark.asyncio
async def test_req_rejects_tag_p_filter_not_64_char_hex():
    """
    NIP-01: "The ids, authors, #e and #p filter lists MUST contain
    exact 64-character lowercase hex values."
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["REQ", "sub1", {"#p": ["ab" * 31]}]))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "CLOSED"
            assert msg[1] == "sub1"
            assert msg[2].startswith("invalid:")
