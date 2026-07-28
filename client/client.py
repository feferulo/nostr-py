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
        # Per-subscription queues: demux by NIP-01 subscription_id so
        # concurrent REQs on one connection don't share a single stream.
        self._event_queues: dict[str, asyncio.Queue[dict]] = {}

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
        """Send a REQ and consume messages until EOSE for that sub_id."""
        self._event_queues[sub_id] = asyncio.Queue()
        await self._ws.send(json.dumps(["REQ", sub_id, *filters]))
        while True:
            raw = await self._ws.recv()
            message = json.loads(raw)
            if message[0] == "EOSE" and message[1] == sub_id:
                break
            if message[0] == "EVENT":
                self._enqueue_event(message[1], message[2])

    async def close(self, sub_id: str) -> None:
        """Send a CLOSE message to terminate a subscription."""
        await self._ws.send(json.dumps(["CLOSE", sub_id]))

    async def next_event(self, sub_id: str) -> dict:
        """Wait for the next event belonging to the given subscription."""
        queue = self._event_queues.setdefault(sub_id, asyncio.Queue())
        while queue.empty():
            raw = await self._ws.recv()
            message = json.loads(raw)
            if message[0] == "EVENT":
                self._enqueue_event(message[1], message[2])
        return await queue.get()

    def _enqueue_event(self, sub_id: str, event: dict) -> None:
        queue = self._event_queues.setdefault(sub_id, asyncio.Queue())
        queue.put_nowait(event)

    async def __aenter__(self):
        self._ws = await websockets.connect(self._uri)
        return self

    async def __aexit__(self, *exc):
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
