import argparse
import asyncio
import json
import time

import websockets
from coincurve import PrivateKey

from nostr.event import make_event


async def publish_batch(url: str, messages: list[str]) -> list[float]:
    latencies = []
    errors = 0
    async with websockets.connect(url) as ws:
        for msg in messages:
            start = time.monotonic()
            await ws.send(msg)
            raw = await ws.recv()
            elapsed = time.monotonic() - start
            latencies.append(elapsed)

            response = json.loads(raw)
            if not response[2]:
                errors += 1
    return latencies


async def run(url: str, count: int, connections: int):
    sk = PrivateKey()
    total = count * connections
    print(f"Pre-building {total} events ({count} per connection)...")
    batches = [
        [json.dumps(["EVENT", make_event(sk, content=f"stress c{c} e{i}", kind=1)]) for i in range(count)]
        for c in range(connections)
    ]

    print(f"Publishing to {url} ({connections} connection(s), {count} events each)...")

    wall_start = time.monotonic()
    results = await asyncio.gather(*[publish_batch(url, batch) for batch in batches])
    wall_elapsed = time.monotonic() - wall_start

    latencies = sorted(lat for batch in results for lat in batch)
    avg = sum(latencies) / total
    p50 = latencies[int(total * 0.50)]
    p95 = latencies[int(total * 0.95)]
    p99 = latencies[int(total * 0.99)]

    print(f"\n--- Results ({total} events, {connections} connection(s)) ---")
    print(f"Wall time:  {wall_elapsed:.2f}s")
    print(f"Throughput: {total / wall_elapsed:.1f} events/s")
    print(f"Latency avg: {avg * 1000:.1f}ms")
    print(f"Latency p50: {p50 * 1000:.1f}ms")
    print(f"Latency p95: {p95 * 1000:.1f}ms")
    print(f"Latency p99: {p99 * 1000:.1f}ms")


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Write throughput stress test. "
            "Publishes events over WebSocket connections and measures throughput and latency. "
            "Events are pre-built before the timed section so only relay processing time is measured."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--url", default="ws://localhost:9700", help="Relay WebSocket URL")
    parser.add_argument("--count", type=int, default=1000, help="Number of events per connection")
    parser.add_argument("--connections", type=int, default=1, help="Number of concurrent connections")
    args = parser.parse_args()

    asyncio.run(run(args.url, args.count, args.connections))


if __name__ == "__main__":
    main()
