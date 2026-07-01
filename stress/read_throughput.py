import argparse
import asyncio
import json
import secrets
import time

import websockets
from coincurve import PrivateKey

from nostr.event import make_event


async def seed(url: str, events: list[dict]) -> None:
    async with websockets.connect(url) as ws:
        for event in events:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await ws.recv()
            response = json.loads(raw)
            if not response[2]:
                raise RuntimeError(f"Seed rejected: {response}")


async def query_batch(url: str, count: int, filter_: dict) -> list[float]:
    latencies = []
    async with websockets.connect(url) as ws:
        for i in range(count):
            sub_id = f"sub{i}"
            start = time.monotonic()
            await ws.send(json.dumps(["REQ", sub_id, filter_]))
            while True:
                msg = json.loads(await ws.recv())
                if msg[0] == "EOSE":
                    break
            latencies.append(time.monotonic() - start)
            await ws.send(json.dumps(["CLOSE", sub_id]))
    return latencies


async def run(url: str, seed_count: int, queries: int, connections: int, limit: int | None,
              matches: int):
    sk = PrivateKey()
    print(f"Seeding {seed_count} events...")

    tag_value = secrets.token_hex(32)
    events = [
        make_event(sk, content=f"seed {i}", kind=1, tags=[["e", tag_value]])
        for i in range(matches)
    ]
    events += [
        make_event(sk, content=f"noise {i}", kind=1, tags=[["e", secrets.token_hex(32)]])
        for i in range(seed_count - matches)
    ]
    filter_ = {"#e": [tag_value]}
    await seed(url, events)

    if limit is not None:
        filter_["limit"] = limit

    total = queries * connections
    returning = min(matches, limit) if limit is not None else matches
    print(
        f"Querying {url} ({connections} connection(s), {queries} queries each, "
        f"~{returning} events per query, filtered by #e tag)..."
    )

    wall_start = time.monotonic()
    results = await asyncio.gather(
        *[query_batch(url, queries, filter_) for _ in range(connections)]
    )
    wall_elapsed = time.monotonic() - wall_start

    latencies = sorted(lat for batch in results for lat in batch)
    avg = sum(latencies) / total
    p50 = latencies[int(total * 0.50)]
    p95 = latencies[int(total * 0.95)]
    p99 = latencies[int(total * 0.99)]

    print(f"\n--- Results ({total} queries, {connections} connection(s), ~{returning} events/query) ---")
    print(f"Wall time:   {wall_elapsed:.2f}s")
    print(f"Throughput:  {total / wall_elapsed:.1f} queries/s")
    print(f"Latency avg: {avg * 1000:.1f}ms")
    print(f"Latency p50: {p50 * 1000:.1f}ms")
    print(f"Latency p95: {p95 * 1000:.1f}ms")
    print(f"Latency p99: {p99 * 1000:.1f}ms")


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Read throughput stress test. "
            "Seeds the relay with events, then sends concurrent REQ queries "
            "and measures query throughput and latency (REQ to EOSE)."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--url", default="ws://localhost:9700", help="Relay WebSocket URL")
    parser.add_argument("--seed", type=int, default=1000, help="Number of events to pre-populate")
    parser.add_argument("--queries", type=int, default=200, help="Number of queries per connection")
    parser.add_argument("--connections", type=int, default=4, help="Number of concurrent connections")
    parser.add_argument("--limit", type=int, default=None, help="events returned per query (omit for all)")
    parser.add_argument(
        "--matches", type=int, default=50,
        help=(
            "Number of seeded events that carry the target #e tag value "
            "(the rest are noise events with their own distinct tag values), modeling a "
            "realistic query like 'replies to this post' rather than 'every event I seeded'"
        ),
    )
    args = parser.parse_args()

    asyncio.run(run(args.url, args.seed, args.queries, args.connections, args.limit, args.matches))


if __name__ == "__main__":
    main()
