import argparse
import asyncio
import logging

from prometheus_client import start_http_server

from relay.server import RelayServer

METRICS_PORT = 9701


def parse_args():
    parser = argparse.ArgumentParser(description="Nostr relay server")
    parser.add_argument("--port", type=int, default=9700, help="WebSocket port (default: 9700)")
    parser.add_argument("--db", default=":memory:", help="SQLite database path (default: :memory:)")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    return parser.parse_args()


async def main():
    args = parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    start_http_server(METRICS_PORT)
    server = RelayServer(host="localhost", port=args.port, db_path=args.db)
    async with server.run():
        print(f"Relay running at {server.uri}")
        print(f"Metrics at http://localhost:{METRICS_PORT}/metrics")
        await asyncio.Future()


asyncio.run(main())
