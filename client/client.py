import websockets


class NostrClient:
    """A minimal Nostr client that connects to a relay over WebSocket."""

    def __init__(self, uri: str):
        self._uri = uri
        self._ws: websockets.ClientConnection | None = None

    @property
    def connected(self) -> bool:
        return self._ws is not None and self._ws.state.name == "OPEN"

    async def __aenter__(self):
        self._ws = await websockets.connect(self._uri)
        return self

    async def __aexit__(self, *exc):
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
