import asyncio
import hashlib
import json
import time

import pytest
import websockets
from coincurve import PrivateKey

from relay.server import RelayServer


def make_event(private_key: PrivateKey, content: str = "hello", kind: int = 1,
               created_at: int | None = None) -> dict:
    """Build a valid NIP-01 event signed with the given key."""
    pubkey = private_key.public_key.format(compressed=True)[1:].hex()
    if created_at is None:
        created_at = int(time.time())
    tags = []

    # NIP-01: id = sha256 of [0, pubkey, created_at, kind, tags, content]
    serialized = json.dumps(
        [0, pubkey, created_at, kind, tags, content],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    event_id = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    # NIP-01: sig is a Schnorr signature over the 32-byte event id
    sig = private_key.sign_schnorr(bytes.fromhex(event_id)).hex()

    return {
        "id": event_id,
        "pubkey": pubkey,
        "created_at": created_at,
        "kind": kind,
        "tags": tags,
        "content": content,
        "sig": sig,
    }


@pytest.mark.asyncio
async def test_relay_responds_ok_to_event():
    """
    NIP-01: Relays send OK messages in response to EVENT messages from clients.
    '["OK", <event_id>, true|false, <message>]'

    The simplest acceptance case: a well-formed, correctly signed EVENT
    should receive ["OK", <id>, true, ""].
    """
    sk = PrivateKey()
    event = make_event(sk)

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=2)
            response = json.loads(raw)

            assert response == ["OK", event["id"], True, ""]


@pytest.mark.asyncio
async def test_relay_rejects_event_with_invalid_id():
    """
    NIP-01: id is the sha256 of the serialized event. If the id doesn't
    match the content, the relay must reject it.
    """
    sk = PrivateKey()
    event = make_event(sk)
    event["id"] = "ff" * 32  # wrong id

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=2)
            response = json.loads(raw)

            assert response[0] == "OK"
            assert response[1] == event["id"]
            assert response[2] is False
            assert response[3].startswith("invalid:")


@pytest.mark.asyncio
async def test_relay_rejects_event_with_invalid_sig():
    """
    NIP-01: sig is a Schnorr signature over the event id, verifiable
    against the pubkey. A bad signature must be rejected.
    """
    sk = PrivateKey()
    event = make_event(sk)
    event["sig"] = "ab" * 64  # wrong signature, correct id

    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await asyncio.wait_for(ws.recv(), timeout=2)
            response = json.loads(raw)

            assert response[0] == "OK"
            assert response[1] == event["id"]
            assert response[2] is False
            assert response[3].startswith("invalid:")
