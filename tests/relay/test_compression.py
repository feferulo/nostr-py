import pytest
import websockets


@pytest.mark.asyncio
async def test_server_does_not_negotiate_permessage_deflate(relay_server):
    """The relay's outbound path is dominated by serializing and writing
    many small JSON frames; per-message deflate compression costs more
    event-loop CPU than the bandwidth it saves (profiling under load
    attributed ~12% of on-CPU time to zlib in the send path). The server
    therefore disables WebSocket compression: a client that offers
    permessage-deflate (websockets.connect does by default) must get no
    compression extension negotiated.
    """
    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            assert ws.protocol.extensions == []
