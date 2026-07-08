import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import websockets

from relay.broadcaster import Broadcaster, LocalBroadcaster
from relay.event import KindType, ValidationError, kind_type, matches_filter, validate_event, validate_filter
from relay.metrics import EVENT_PROCESSING_TIME, QUERY_TIME, REQ_TIME
from relay.storage import EventReader, EventStorage
from relay.store_event import StoreEvent, WriteSubmitter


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
                 db_path: Path | str = ":memory:",
                 write_submitter: WriteSubmitter | None = None,
                 broadcaster: Broadcaster | None = None):
        self.host = host
        self._requested_port = port
        self._server: websockets.Server | None = None
        storage = EventStorage(db_path)
        self._storage: EventReader = storage
        self._subscriptions: dict[websockets.ServerConnection, dict[str, list[dict]]] = {}
        self._write_submitter: WriteSubmitter = write_submitter or StoreEvent(storage)
        self._broadcaster: Broadcaster = broadcaster or LocalBroadcaster()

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
        # Serialize the event body once and reuse it for every matching
        # subscriber. Under fanout a single event can match many open
        # subscriptions; re-encoding the identical event per subscriber
        # showed up as a measurable share of on-CPU event-loop time in
        # profiling. Only the small, per-subscription sub_id is encoded in
        # the loop. The f-string reproduces json.dumps(["EVENT", sub_id,
        # event]) byte-for-byte (default ", " item separators), so the wire
        # output is unchanged.
        event_json = json.dumps(event)
        stale = set()
        for ws, subs in self._subscriptions.items():
            for sub_id, filters in subs.items():
                if any(matches_filter(event, f) for f in filters):
                    message = f'["EVENT", {json.dumps(sub_id)}, {event_json}]'
                    try:
                        await ws.send(message)
                    except websockets.exceptions.ConnectionClosed:
                        logger.debug(
                            "dropping stale connection (%s)", ws.remote_address,
                        )
                        stale.add(ws)
                        break
        # Deferred until iteration over self._subscriptions.items() above
        # is finished — deleting from it mid-iteration would raise
        # RuntimeError: dictionary changed size during iteration.
        for ws in stale:
            del self._subscriptions[ws]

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
                    if kind_type(event["kind"]) == KindType.EPHEMERAL:
                        # Never stored per NIP-01, so there's no accept/reject
                        # decision to defer to the write submitter.
                        await websocket.send(json.dumps(["OK", event["id"], True, ""]))
                        await self._broadcaster.publish(event)
                    else:
                        result = await self._write_submitter.submit(event)
                        await websocket.send(json.dumps(
                            ["OK", event["id"], result["ok"], result["reason"]]))
                        if result["stored"]:
                            await self._broadcaster.publish(event)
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

    async def _consume_broadcaster(self) -> None:
        subscription = await self._broadcaster.subscribe()
        async for event in subscription:
            await self._notify_subscribers(event)

    @asynccontextmanager
    async def run(self):
        self._server = await websockets.serve(
            self._handle_connection, self.host, self._requested_port,
            # compression=None disables WebSocket per-message deflate. The
            # relay's hot path is serializing and writing many small JSON
            # frames; profiling under load attributed ~12% of on-CPU
            # event-loop time to zlib in the send path, for bandwidth
            # savings that don't matter on a LAN/localhost relay.
            compression=None,
        )
        consume_task = asyncio.create_task(self._consume_broadcaster())
        try:
            yield self
        finally:
            consume_task.cancel()
            with suppress(asyncio.CancelledError):
                await consume_task
            self._server.close()
            await self._server.wait_closed()
            self._server = None
