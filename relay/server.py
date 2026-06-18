import json
from contextlib import asynccontextmanager

import websockets

from relay.event import ValidationError, matches_filter, validate_event, validate_filter


class RelayServer:
    """
    A Nostr relay server, per NIP-01.

    Accepts WebSocket connections and handles all three client message types:
    - EVENT: validates (id + Schnorr signature) and stores accepted events.
      New events are pushed to matching open subscriptions in real time.
    - REQ: returns stored events matching the provided filters, followed
      by EOSE, then keeps the subscription open for real-time updates.
      Supports ids, authors, kinds, since, until, limit, and #tag filters.
    - CLOSE: terminates a subscription so it stops receiving events.

    Malformed messages (invalid JSON, unknown types) receive a NOTICE
    response without killing the connection.

    Events are stored in memory for the lifetime of the server instance.
    """

    def __init__(self, host: str = "localhost", port: int = 0):
        self.host = host
        self._requested_port = port
        self._server: websockets.Server | None = None
        self._events: list[dict] = []
        self._event_ids: set[str] = set()
        self._subscriptions: dict[websockets.ServerConnection, dict[str, list[dict]]] = {}

    @property
    def port(self) -> int:
        """The actual port the server is bound to (resolved after start)."""
        if self._server is None:
            raise RuntimeError("Server has not been started yet")
        return self._server.sockets[0].getsockname()[1]

    @property
    def uri(self) -> str:
        return f"ws://{self.host}:{self.port}"

    async def _notify_subscribers(self, event: dict) -> None:
        for ws, subs in self._subscriptions.items():
            for sub_id, filters in subs.items():
                if any(matches_filter(event, f) for f in filters):
                    await ws.send(json.dumps(["EVENT", sub_id, event]))

    async def _handle_connection(self, websocket: websockets.ServerConnection) -> None:
        self._subscriptions[websocket] = {}
        try:
            async for raw in websocket:
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send(json.dumps(
                        ["NOTICE", "error: invalid JSON"]))
                    continue
                if message[0] == "EVENT":
                    event = message[1]
                    try:
                        validate_event(event)
                    except ValidationError as e:
                        await websocket.send(json.dumps(
                            ["OK", event["id"], False, str(e)]))
                        continue
                    if event["id"] in self._event_ids:
                        await websocket.send(json.dumps(
                            ["OK", event["id"], True, "duplicate: already have this event"]))
                    else:
                        self._event_ids.add(event["id"])
                        self._events.append(event)
                        await websocket.send(json.dumps(["OK", event["id"], True, ""]))
                        await self._notify_subscribers(event)
                elif message[0] == "REQ":
                    sub_id = message[1]
                    try:
                        if not sub_id or len(sub_id) > 64:
                            raise ValidationError(
                                "invalid: subscription id must be 1-64 characters")
                        filters = message[2:]
                        for f in filters:
                            validate_filter(f)
                    except ValidationError as e:
                        await websocket.send(json.dumps(
                            ["CLOSED", sub_id, str(e)]))
                        continue
                    self._subscriptions[websocket][sub_id] = filters
                    matched_ids = set()
                    matched = []
                    for f in filters:
                        hits = [e for e in self._events if matches_filter(e, f)]
                        hits.sort(key=lambda e: (-e["created_at"], e["id"]))
                        if "limit" in f:
                            hits = hits[:f["limit"]]
                        for e in hits:
                            if e["id"] not in matched_ids:
                                matched_ids.add(e["id"])
                                matched.append(e)
                    for event in matched:
                        await websocket.send(json.dumps(["EVENT", sub_id, event]))
                    await websocket.send(json.dumps(["EOSE", sub_id]))
                elif message[0] == "CLOSE":
                    sub_id = message[1]
                    self._subscriptions[websocket].pop(sub_id, None)
                else:
                    await websocket.send(json.dumps(
                        ["NOTICE", f"error: unknown message type '{message[0]}'"]))
        finally:
            del self._subscriptions[websocket]

    @asynccontextmanager
    async def run(self):
        self._server = await websockets.serve(
            self._handle_connection, self.host, self._requested_port
        )
        try:
            yield self
        finally:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
