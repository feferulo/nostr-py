import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.asyncio
async def test_relay_responds_ok_to_event(relay_server):
    """
    NIP-01: Relays send OK messages in response to EVENT messages from clients.
    '["OK", <event_id>, true|false, <message>]'

    The simplest acceptance case: a well-formed, correctly signed EVENT
    should receive ["OK", <id>, true, ""].
    """
    sk = PrivateKey()
    event = make_event(sk)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=2)
            response = json.loads(raw)

            assert response == ["OK", event["id"], True, ""]


@pytest.mark.asyncio
async def test_relay_rejects_event_with_invalid_id(relay_server):
    """
    NIP-01: id is the sha256 of the serialized event. If the id doesn't
    match the content, the relay must reject it.
    """
    sk = PrivateKey()
    event = make_event(sk)
    event["id"] = "ff" * 32  # wrong id

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=2)
            response = json.loads(raw)

            assert response[0] == "OK"
            assert response[1] == event["id"]
            assert response[2] is False
            assert response[3].startswith("invalid:")


@pytest.mark.asyncio
async def test_relay_rejects_event_with_invalid_sig(relay_server):
    """
    NIP-01: sig is a Schnorr signature over the event id, verifiable
    against the pubkey. A bad signature must be rejected.
    """
    sk = PrivateKey()
    event = make_event(sk)
    event["sig"] = "ab" * 64  # wrong signature, correct id

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=2)
            response = json.loads(raw)

            assert response[0] == "OK"
            assert response[1] == event["id"]
            assert response[2] is False
            assert response[3].startswith("invalid:")
