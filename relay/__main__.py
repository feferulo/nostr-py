import asyncio

from relay.server import RelayServer


async def main():
    server = RelayServer(host="localhost", port=9700)
    async with server.run():
        print(f"Relay running at {server.uri}")
        await asyncio.Future()


asyncio.run(main())
