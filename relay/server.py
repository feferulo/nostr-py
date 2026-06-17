from contextlib import asynccontextmanager

import websockets


class RelayServer:
    """
    A Nostr relay, per NIP-01: "Relays expose a websocket endpoint to
    which clients can connect."

    This is intentionally minimal right now — it only accepts
    connections. Message handling (EVENT/REQ/CLOSE) will be added in
    later iterations as we write tests for them.
    """

    def __init__(self, host: str = "localhost", port: int = 0):
        self.host = host
        self._requested_port = port
        self._server: websockets.Server | None = None

    @property
    def port(self) -> int:
        """The actual port the server is bound to (resolved after start)."""
        if self._server is None:
            raise RuntimeError("Server has not been started yet")
        return self._server.sockets[0].getsockname()[1]

    async def _handle_connection(self, websocket: websockets.ServerConnection) -> None:
        # No message handling yet. Just keep the connection open until
        # the client disconnects.
        async for _message in websocket:
            pass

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
