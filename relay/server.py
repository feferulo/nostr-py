import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import websockets

from relay.event import KindType, ValidationError, kind_type, matches_filter, validate_event, validate_filter
from relay.metrics import EVENT_PROCESSING_TIME, QUERY_TIME, REQ_TIME
from relay.storage import EventStorage


logger = logging.getLogger(__name__)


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

    Events are stored in a SQLite database.
    """

    def __init__(self, host: str = "localhost", port: int = 0,
                 db_path: Path | str = ":memory:"):
        self.host = host
        self._requested_port = port
        self._server: websockets.Server | None = None
        self._storage = EventStorage(db_path)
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
                if not isinstance(message, list) or len(message) < 2:
                    await websocket.send(json.dumps(
                        ["NOTICE", "error: message must be a JSON array with at least 2 elements"]))
                    continue
                if message[0] == "EVENT":
                    start = time.monotonic()
                    event = message[1]
                    if "id" not in event:
                        await websocket.send(json.dumps(
                            ["NOTICE", "error: event missing required field 'id'"]))
                        continue
                    try:
                        validate_event(event)
                    except ValidationError as e:
                        await websocket.send(json.dumps(
                            ["OK", event["id"], False, str(e)]))
                        EVENT_PROCESSING_TIME.observe(time.monotonic() - start)
                        continue
                    if kind_type(event["kind"]) == KindType.UNDEFINED:
                        await websocket.send(json.dumps(
                            ["OK", event["id"], False,
                             "invalid: unsupported event kind"]))
                        EVENT_PROCESSING_TIME.observe(time.monotonic() - start)
                        continue
                    if self._storage.has(event["id"]):
                        await websocket.send(json.dumps(
                            ["OK", event["id"], True, "duplicate: already have this event"]))
                    else:
                        match kind_type(event["kind"]):
                            case KindType.EPHEMERAL:
                                pass
                            case KindType.REPLACEABLE:
                                self._storage.store_replaceable(event)
                            case KindType.ADDRESSABLE:
                                self._storage.store_addressable(event)
                            case _:
                                self._storage.add(event)
                        await websocket.send(json.dumps(["OK", event["id"], True, ""]))
                        await self._notify_subscribers(event)
                    EVENT_PROCESSING_TIME.observe(time.monotonic() - start)
                elif message[0] == "REQ":
                    if len(message) < 3:
                        await websocket.send(json.dumps(
                            ["NOTICE", "error: REQ requires a subscription id and at least one filter"]))
                        continue
                    req_start = time.monotonic()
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
                    query_start = time.monotonic()
                    matched = self._storage.query(filters)
                    QUERY_TIME.observe(time.monotonic() - query_start)
                    for event in matched:
                        await websocket.send(json.dumps(["EVENT", sub_id, event]))
                    await websocket.send(json.dumps(["EOSE", sub_id]))
                    REQ_TIME.observe(time.monotonic() - req_start)
                elif message[0] == "CLOSE":
                    sub_id = message[1]
                    self._subscriptions[websocket].pop(sub_id, None)
                else:
                    await websocket.send(json.dumps(
                        ["NOTICE", f"error: unknown message type '{message[0]}'"]))
        except websockets.exceptions.ConnectionClosedError as e:
            logger.debug("connection closed (%s): %s", websocket.remote_address, e)
        except Exception:
            logger.exception("connection handler error (%s)", websocket.remote_address)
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
