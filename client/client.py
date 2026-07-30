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
        self._eose_waiters: dict[str, asyncio.Event] = {}
        self._ok_waiters: dict[str, asyncio.Future[list]] = {}
        self._reader_task: asyncio.Task | None = None

    @property
    def connected(self) -> bool:
        return self._ws is not None and self._ws.state.name == "OPEN"

    async def publish(self, content: str, kind: int = 1) -> list:
        """Build, sign, and send an event. Returns the relay's OK response."""
        event = make_event(self._private_key, content=content, kind=kind)
        fut: asyncio.Future[list] = asyncio.get_running_loop().create_future()
        self._ok_waiters[event["id"]] = fut
        await self._ws.send(json.dumps(["EVENT", event]))
        try:
            return await fut
        finally:
            self._ok_waiters.pop(event["id"], None)

    async def subscribe(self, sub_id: str, *filters: dict) -> None:
        """Send a REQ and wait until EOSE for that sub_id."""
        self._event_queues[sub_id] = asyncio.Queue()
        eose = asyncio.Event()
        self._eose_waiters[sub_id] = eose
        await self._ws.send(json.dumps(["REQ", sub_id, *filters]))
        await eose.wait()

    async def close(self, sub_id: str) -> None:
        """Send a CLOSE message to terminate a subscription."""
        await self._ws.send(json.dumps(["CLOSE", sub_id]))

    async def next_event(self, sub_id: str) -> dict:
        """Wait for the next event belonging to the given subscription."""
        queue = self._event_queues.setdefault(sub_id, asyncio.Queue())
        return await queue.get()

    def _enqueue_event(self, sub_id: str, event: dict) -> None:
        queue = self._event_queues.setdefault(sub_id, asyncio.Queue())
        queue.put_nowait(event)

    async def _read_loop(self) -> None:
        """Sole owner of ws.recv(); demux frames to per-sub waiters/queues."""
        assert self._ws is not None
        try:
            while True:
                raw = await self._ws.recv()
                message = json.loads(raw)
                typ = message[0]
                if typ == "EVENT":
                    self._enqueue_event(message[1], message[2])
                elif typ == "EOSE":
                    waiter = self._eose_waiters.get(message[1])
                    if waiter is not None:
                        waiter.set()
                elif typ == "OK":
                    fut = self._ok_waiters.get(message[1])
                    if fut is not None and not fut.done():
                        fut.set_result(message)
        except (asyncio.CancelledError, websockets.exceptions.ConnectionClosed):
            return

    async def __aenter__(self):
        self._ws = await websockets.connect(self._uri)
        self._reader_task = asyncio.create_task(self._read_loop())
        return self

    async def __aexit__(self, *exc):
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
