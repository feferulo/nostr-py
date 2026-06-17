import json
from contextlib import asynccontextmanager

import websockets

from relay.event import matches_filter, validate_event


class RelayServer:
    """
    A Nostr relay server, per NIP-01.

    Accepts WebSocket connections and handles client messages:
    - EVENT: validates (id + Schnorr signature) and stores accepted events.
    - REQ: returns stored events matching the provided filters, followed
      by EOSE. Supports ids, authors, kinds, since, until, and limit.

    Events are stored in memory for the lifetime of the server instance.
    """

    def __init__(self, host: str = "localhost", port: int = 0):
        self.host = host
        self._requested_port = port
        self._server: websockets.Server | None = None
        self._events: list[dict] = []

    @property
    def port(self) -> int:
        """The actual port the server is bound to (resolved after start)."""
        if self._server is None:
            raise RuntimeError("Server has not been started yet")
        return self._server.sockets[0].getsockname()[1]

    async def _handle_connection(self, websocket: websockets.ServerConnection) -> None:
        async for raw in websocket:
            message = json.loads(raw)
            if message[0] == "EVENT":
                event = message[1]
                reason = validate_event(event)
                if reason is None:
                    self._events.append(event)
                    await websocket.send(json.dumps(["OK", event["id"], True, ""]))
                else:
                    await websocket.send(json.dumps(["OK", event["id"], False, reason]))
            elif message[0] == "REQ":
                sub_id = message[1]
                filters = message[2:]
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
