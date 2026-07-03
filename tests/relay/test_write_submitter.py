import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


class FakeWriteSubmitter:
    """Records every event it's asked to submit and always returns a
    fixed, distinctive result — lets a test prove the RelayServer defers
    the accept/reject decision to whatever's injected, instead of
    deciding for itself via direct storage calls."""

    def __init__(self, result: dict | None = None):
        self.submitted: list[dict] = []
        self._result = result or {
            "ok": False, "reason": "blocked: test double rejected this", "stored": False
        }

    async def submit(self, event: dict) -> dict:
        self.submitted.append(event)
        return self._result


@pytest.mark.asyncio
async def test_relay_server_uses_injected_write_submitter(make_relay_server):
    """A non-ephemeral EVENT's OK response comes verbatim from the
    injected write_submitter's result, not from RelayServer's own
    has()-check-then-store logic."""
    fake_submitter = FakeWriteSubmitter()
    server = make_relay_server(write_submitter=fake_submitter)

    sk = PrivateKey()
    event = make_event(sk, kind=1)

    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            response = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

    assert fake_submitter.submitted == [event]
    assert response == ["OK", event["id"], False, "blocked: test double rejected this"]


@pytest.mark.asyncio
async def test_relay_server_notifies_subscribers_when_submitter_reports_stored(make_relay_server):
    """Delivering the event to matching local subscribers is RelayServer's
    own responsibility, driven by the submitter's `stored` flag — not
    something the submitter does itself. A submitter that does nothing
    but report `stored: True` should still result in real fanout."""
    fake_submitter = FakeWriteSubmitter(
        result={"ok": True, "reason": "", "stored": True}
    )
    server = make_relay_server(write_submitter=fake_submitter)

    sk = PrivateKey()
    event = make_event(sk, content="live event", kind=1)

    async with server.run():
        async with websockets.connect(server.uri) as subscriber, \
                   websockets.connect(server.uri) as publisher:
            await subscriber.send(json.dumps(["REQ", "sub1", {"kinds": [1]}]))
            eose = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]

            await publisher.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(publisher.recv(), timeout=2))
            assert ok == ["OK", event["id"], True, ""]

            msg = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=2))
            assert msg == ["EVENT", "sub1", event]


@pytest.mark.asyncio
async def test_ephemeral_event_bypasses_write_submitter(make_relay_server):
    """Ephemeral events (20000-29999) are never stored per NIP-01, so they
    shouldn't be routed through the write_submitter at all — there's no
    storage decision to defer for something that's never persisted."""
    fake_submitter = FakeWriteSubmitter()
    server = make_relay_server(write_submitter=fake_submitter)

    sk = PrivateKey()
    event = make_event(sk, content="ephemeral", kind=20000)

    async with server.run():
        async with websockets.connect(server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event]))
            response = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

    assert fake_submitter.submitted == []
    assert response == ["OK", event["id"], True, ""]
