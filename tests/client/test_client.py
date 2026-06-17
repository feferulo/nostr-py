import pytest

from client.client import NostrClient
from relay.server import RelayServer


@pytest.mark.asyncio
async def test_client_connects_to_relay():
    """
    The most basic client contract: it can connect to a relay and
    disconnect cleanly.
    """
    server = RelayServer(host="localhost", port=0)
    async with server.run():
        async with NostrClient(server.uri) as client:
            assert client.connected
