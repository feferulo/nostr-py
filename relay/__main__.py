import asyncio

from prometheus_client import start_http_server

from relay.server import RelayServer

METRICS_PORT = 9701


async def main():
    start_http_server(METRICS_PORT)
    server = RelayServer(host="localhost", port=9700)
    async with server.run():
        print(f"Relay running at {server.uri}")
        print(f"Metrics at http://localhost:{METRICS_PORT}/metrics")
        await asyncio.Future()


asyncio.run(main())
