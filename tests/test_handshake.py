import pytest
import websockets

from relay.server import RelayServer


@pytest.mark.asyncio
async def test_client_can_open_websocket_connection():
    """
    NIP-01: "Relays expose a websocket endpoint to which clients can connect."

    The most basic contract: starting the relay gives us something
    listening on a host/port, and a websocket client can connect to it
    without the connection being immediately rejected or closed.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        uri = f"ws://localhost:{server.port}"
        async with websockets.connect(uri) as ws:
            # If we get here, the handshake succeeded. Confirm the
            # connection is actually open (not immediately closed by
            # the server) by checking the underlying state.
            assert ws.state.name == "OPEN"
