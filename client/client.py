"""A minimal Nostr client."""

import json

import websockets
from coincurve import PrivateKey

from nostr.event import make_event


class NostrClient:
    """Connects to a Nostr relay and publishes events."""

    def __init__(self, uri: str, private_key: PrivateKey | None = None):
        self._uri = uri
        self._private_key = private_key or PrivateKey()
        self._ws: websockets.ClientConnection | None = None

    @property
    def connected(self) -> bool:
        return self._ws is not None and self._ws.state.name == "OPEN"

    async def publish(self, content: str, kind: int = 1) -> list:
        """Build, sign, and send an event. Returns the relay's OK response."""
        event = make_event(self._private_key, content=content, kind=kind)
        await self._ws.send(json.dumps(["EVENT", event]))
        raw = await self._ws.recv()
        return json.loads(raw)

    async def __aenter__(self):
        self._ws = await websockets.connect(self._uri)
        return self

    async def __aexit__(self, *exc):
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
