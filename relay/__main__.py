import argparse
import asyncio
import logging

from prometheus_client import start_http_server

from relay.broadcaster import RedisBroadcaster
from relay.server import RelayServer
from relay.write_queue import WriteQueue

DEFAULT_METRICS_PORT = 9701


def parse_args():
    parser = argparse.ArgumentParser(description="Nostr relay server")
    parser.add_argument("--host", default="localhost",
                         help="Bind address (default: localhost). Use 0.0.0.0 when a "
                              "container (e.g. the nginx load balancer) needs to reach "
                              "this process via the host's network — 'localhost' is only "
                              "reachable from the host's own loopback interface.")
    parser.add_argument("--port", type=int, default=9700, help="WebSocket port (default: 9700)")
    parser.add_argument("--db", default=":memory:", help="SQLite database path (default: :memory:)")
    parser.add_argument("--metrics-port", type=int, default=DEFAULT_METRICS_PORT,
                         help=f"Prometheus metrics port (default: {DEFAULT_METRICS_PORT}) — "
                              "give each instance its own when running more than one on one host")
    parser.add_argument(
        "--redis-url", default=None,
        help="If set, run as a connection handler in a multi-process deployment: "
             "writes submit to a Writer process via WriteQueue over this Redis "
             "instead of deciding locally, and fanout goes through RedisBroadcaster "
             "instead of an in-process queue. Requires a separate 'python -m "
             "relay.writer' process sharing the same --db."
    )
    parser.add_argument("--debug", action="store_true",
                         help="Enable debug logging (default: WARNING only — INFO would "
                              "include the websockets library's own connection-open/closed "
                              "messages for every connection, noisy during stress tests)")
    return parser.parse_args()


async def main():
    args = parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.WARNING)
    start_http_server(args.metrics_port)

    write_submitter = None
    broadcaster = None
    if args.redis_url:
        write_submitter = WriteQueue(args.redis_url)
        broadcaster = RedisBroadcaster(args.redis_url)

    server = RelayServer(host=args.host, port=args.port, db_path=args.db,
                          write_submitter=write_submitter, broadcaster=broadcaster)
    async with server.run():
        print(f"Relay running at {server.uri}")
        print(f"Metrics at http://localhost:{args.metrics_port}/metrics")
        await asyncio.Future()


asyncio.run(main())
