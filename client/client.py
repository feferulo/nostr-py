"""A minimal Nostr client."""

import asyncio
import json

import websockets
from coincurve import PrivateKey

from nostr.event import make_event


class NostrClient:
    """Connects to a Nostr relay, publishes events, and subscribes."""

    def __init__(self, uri: str, private_key: PrivateKey | None = None):
        self._uri = uri
        self._private_key = private_key or PrivateKey()
        self._ws: websockets.ClientConnection | None = None
        self._event_queue: asyncio.Queue[dict] = asyncio.Queue()

    @property
    def connected(self) -> bool:
        return self._ws is not None and self._ws.state.name == "OPEN"

    async def publish(self, content: str, kind: int = 1) -> list:
        """Build, sign, and send an event. Returns the relay's OK response."""
        event = make_event(self._private_key, content=content, kind=kind)
        await self._ws.send(json.dumps(["EVENT", event]))
        raw = await self._ws.recv()
        return json.loads(raw)

    async def subscribe(self, sub_id: str, *filters: dict) -> None:
        """Send a REQ and consume messages until EOSE."""
        await self._ws.send(json.dumps(["REQ", sub_id, *filters]))
        while True:
            raw = await self._ws.recv()
            message = json.loads(raw)
            if message[0] == "EOSE":
                break
            if message[0] == "EVENT":
                self._event_queue.put_nowait(message[2])

    async def close(self, sub_id: str) -> None:
        """Send a CLOSE message to terminate a subscription."""
        await self._ws.send(json.dumps(["CLOSE", sub_id]))

    async def next_event(self) -> dict:
        """Wait for the next event from any subscription."""
        if self._event_queue.empty():
            raw = await self._ws.recv()
            message = json.loads(raw)
            if message[0] == "EVENT":
                return message[2]
        return await self._event_queue.get()

    async def __aenter__(self):
        self._ws = await websockets.connect(self._uri)
        return self

    async def __aexit__(self, *exc):
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
