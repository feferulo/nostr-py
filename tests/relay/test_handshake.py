import pytest
import websockets


@pytest.mark.asyncio
async def test_client_can_open_websocket_connection(relay_server):
    """
    NIP-01: "Relays expose a websocket endpoint to which clients can connect."

    The most basic contract: starting the relay gives us something
    listening on a host/port, and a websocket client can connect to it
    without the connection being immediately rejected or closed.
    """
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            # If we get here, the handshake succeeded. Confirm the
            # connection is actually open (not immediately closed by
            # the server) by checking the underlying state.
            assert ws.state.name == "OPEN"
