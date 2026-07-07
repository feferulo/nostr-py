"""
Combined write + read + subscriber stress test.

Runs three concurrent populations against the relay simultaneously:
  - Writers:     continuous EVENT publishers (measures write latency)
  - Readers:     continuous REQ queries     (measures read latency)
  - Subscribers: long-lived open subscriptions receiving fanout from every write

This models real relay load: publishers and subscribers active at the same
time, with _notify_subscribers firing on every write while REQ queries are
also competing for the event loop.

Usage:
    # Single run at default concurrency
    uv run python stress/combined_stress.py

    # Sweep across connection counts to find the inflection point
    uv run python stress/combined_stress.py --sweep

    # Custom single run
    uv run python stress/combined_stress.py --writers 8 --readers 8 --subscribers 8

    # Against a horizontally-scaled deployment: round-robin across multiple
    # connection-handler processes instead of one
    uv run python stress/combined_stress.py --sweep \
        --url ws://localhost:9800 ws://localhost:9802 ws://localhost:9804 ws://localhost:9806
"""

import argparse
import asyncio
import json
import logging
import secrets
import time
from dataclasses import dataclass, field

import websockets
from coincurve import PrivateKey

from nostr.event import make_event

logger = logging.getLogger(__name__)


@dataclass
class PopulationResult:
    name: str
    total: int
    wall: float
    latencies: list[float] = field(default_factory=list)
    errors: int = 0

    @property
    def throughput(self) -> float:
        return self.total / self.wall if self.wall > 0 else 0

    @property
    def p50(self) -> float:
        return self._percentile(0.50)

    @property
    def p95(self) -> float:
        return self._percentile(0.95)

    @property
    def p99(self) -> float:
        return self._percentile(0.99)

    def _percentile(self, p: float) -> float:
        if not self.latencies:
            return 0.0
        s = sorted(self.latencies)
        return s[int(len(s) * p)]


# ---------------------------------------------------------------------------
# Population workers
# ---------------------------------------------------------------------------

async def writer_worker(url: str, events: list[str], stop: asyncio.Event) -> PopulationResult:
    """Publish pre-built unique events in order until stop is set or the pool
    runs out. Never recycles events: sending the same event twice would hit
    the relay's duplicate short-circuit (an id lookup, not a real write),
    silently turning this into a duplicate-detection benchmark instead of a
    write-throughput one."""
    latencies = []
    errors = 0
    idx = 0
    start = time.monotonic()

    async with websockets.connect(url) as ws:
        while not stop.is_set() and idx < len(events):
            msg = events[idx]
            t0 = time.monotonic()
            await ws.send(msg)
            raw = await ws.recv()
            latencies.append(time.monotonic() - t0)
            response = json.loads(raw)
            # OK response: ["OK", id, bool, reason]
            if len(response) >= 3 and not response[2]:
                errors += 1
            idx += 1

        if idx >= len(events) and not stop.is_set():
            logger.warning(
                "writer exhausted its %d-event pool before duration elapsed — "
                "throughput is understated. Increase --events-per-writer.",
                len(events),
            )

    return PopulationResult(
        name="writer",
        total=idx,
        wall=time.monotonic() - start,
        latencies=latencies,
        errors=errors,
    )


async def reader_worker(url: str, filter_: dict, stop: asyncio.Event) -> PopulationResult:
    """Send REQ queries in a loop until stop is set, measuring REQ-to-EOSE latency."""
    latencies = []
    count = 0
    start = time.monotonic()

    async with websockets.connect(url) as ws:
        while not stop.is_set():
            sub_id = secrets.token_hex(8)
            t0 = time.monotonic()
            await ws.send(json.dumps(["REQ", sub_id, filter_]))
            while True:
                msg = json.loads(await ws.recv())
                if msg[0] == "EOSE":
                    break
                # Ignore EVENT messages while draining
            latencies.append(time.monotonic() - t0)
            await ws.send(json.dumps(["CLOSE", sub_id]))
            count += 1

    return PopulationResult(
        name="reader",
        total=count,
        wall=time.monotonic() - start,
        latencies=latencies,
    )


async def subscriber_worker(url: str, filter_: dict, stop: asyncio.Event) -> PopulationResult:
    """
    Hold a single open subscription for the duration of the run, counting
    fanout events received. Measures how fanout delivery holds up under
    concurrent write + read pressure.
    """
    received = 0
    start = time.monotonic()
    sub_id = secrets.token_hex(8)

    async with websockets.connect(url) as ws:
        await ws.send(json.dumps(["REQ", sub_id, filter_]))
        # Drain EOSE
        while True:
            msg = json.loads(await ws.recv())
            if msg[0] == "EOSE":
                break

        # Count fanout events until stop is set
        ws_recv = asyncio.ensure_future(ws.recv())
        while not stop.is_set():
            done, _ = await asyncio.wait(
                [ws_recv],
                timeout=0.1,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if done:
                msg = json.loads(ws_recv.result())
                if msg[0] == "EVENT":
                    received += 1
                ws_recv = asyncio.ensure_future(ws.recv())

        ws_recv.cancel()
        await ws.send(json.dumps(["CLOSE", sub_id]))

    return PopulationResult(
        name="subscriber",
        total=received,
        wall=time.monotonic() - start,
    )


# ---------------------------------------------------------------------------
# Seed helpers
# ---------------------------------------------------------------------------

async def seed_relay(url: str, events: list[dict]) -> None:
    """Pre-populate the relay with events for readers to query."""
    async with websockets.connect(url) as ws:
        for event in events:
            await ws.send(json.dumps(["EVENT", event]))
            raw = await ws.recv()
            response = json.loads(raw)
            if len(response) >= 3 and not response[2]:
                raise RuntimeError(f"Seed rejected: {response}")


# ---------------------------------------------------------------------------
# Single run
# ---------------------------------------------------------------------------

async def run_combined(
    urls: list[str],
    n_writers: int,
    n_readers: int,
    n_subscribers: int,
    duration: int,
    seed_count: int,
    matches: int,
    events_per_writer: int,
) -> tuple[PopulationResult, PopulationResult, PopulationResult]:
    # Round-robin each population's workers across the given URLs — with
    # one URL this is identical to today's single-process behavior; with
    # several, it spreads connections across independent connection-handler
    # processes the way a real horizontally-scaled deployment would.
    url = urls[0]
    sk = PrivateKey()
    tag_value = secrets.token_hex(32)
    # Pinned rather than left to make_event's time.time() default: seeding
    # below can take long enough (hundreds of sequential round trips) to
    # cross a second boundary, and the subscriber filter's `since` must not
    # end up later than these events' created_at, or matches_filter would
    # reject every one of them as fanout.
    run_start_ts = int(time.time())

    # Build a distinct, unique event pool per writer (never recycled — see
    # writer_worker). Content includes the writer index so pools can't
    # collide with each other even at the same loop position.
    writer_pools = [
        [
            json.dumps(["EVENT", make_event(
                sk, content=f"stress w{w} e{i}", kind=1, created_at=run_start_ts,
            )])
            for i in range(events_per_writer)
        ]
        for w in range(n_writers)
    ]

    # Build seed corpus for readers: `matches` events with the target tag,
    # the rest are noise
    logger.info("Seeding %d events (%d matching)...", seed_count, matches)
    seed_events = [
        make_event(sk, content=f"seed {i}", kind=1, tags=[["e", tag_value]])
        for i in range(matches)
    ] + [
        make_event(sk, content=f"noise {i}", kind=1, tags=[["e", secrets.token_hex(32)]])
        for i in range(seed_count - matches)
    ]
    await seed_relay(url, seed_events)

    read_filter = {"#e": [tag_value]}
    # Subscribers watch kind-1 events published from this point on. Without
    # `since`, the initial REQ snapshot would include every kind-1 event
    # already on the relay (which grows across repeated stress runs against
    # the same db) and could take far longer to drain than the run itself,
    # starving writers/readers that share the same event loop.
    sub_filter = {"kinds": [1], "since": run_start_ts}

    stop = asyncio.Event()

    # Launch all workers, round-robin across the given URLs
    writer_tasks = [
        asyncio.create_task(writer_worker(urls[i % len(urls)], pool, stop))
        for i, pool in enumerate(writer_pools)
    ]
    reader_tasks = [
        asyncio.create_task(reader_worker(urls[i % len(urls)], read_filter, stop))
        for i in range(n_readers)
    ]
    subscriber_tasks = [
        asyncio.create_task(subscriber_worker(urls[i % len(urls)], sub_filter, stop))
        for i in range(n_subscribers)
    ]

    logger.info(
        "Running for %ds (%dw + %dr + %ds)...",
        duration, n_writers, n_readers, n_subscribers,
    )
    await asyncio.sleep(duration)
    stop.set()

    writer_results = await asyncio.gather(*writer_tasks, return_exceptions=True)
    reader_results = await asyncio.gather(*reader_tasks, return_exceptions=True)
    subscriber_results = await asyncio.gather(*subscriber_tasks, return_exceptions=True)

    def merge(results: list, name: str) -> PopulationResult:
        valid = [r for r in results if isinstance(r, PopulationResult)]
        if not valid:
            return PopulationResult(name=name, total=0, wall=duration)
        total = sum(r.total for r in valid)
        errors = sum(r.errors for r in valid)
        latencies = [lat for r in valid for lat in r.latencies]
        return PopulationResult(
            name=name,
            total=total,
            wall=duration,
            latencies=latencies,
            errors=errors,
        )

    return (
        merge(writer_results, "writer"),
        merge(reader_results, "reader"),
        merge(subscriber_results, "subscriber"),
    )


def print_result(r: PopulationResult, label: str) -> None:
    if r.total == 0:
        print(f"  {label}: no completions")
        return
    if r.latencies:
        print(
            f"  {label}: {r.throughput:.1f}/s  "
            f"p50={r.p50*1000:.1f}ms  "
            f"p95={r.p95*1000:.1f}ms  "
            f"p99={r.p99*1000:.1f}ms"
            + (f"  errors={r.errors}" if r.errors else "")
        )
    else:
        # Subscribers have no per-event latency, just fanout count
        print(f"  {label}: {r.total} events received ({r.throughput:.1f}/s fanout)")


# ---------------------------------------------------------------------------
# Sweep
# ---------------------------------------------------------------------------

SWEEP_LEVELS = [
    (1, 1, 1),
    (2, 2, 2),
    (4, 4, 4),
    (8, 8, 8),
    (16, 16, 16),
    (32, 32, 32),
]


async def run_sweep(
    urls: list[str],
    duration: int,
    seed_count: int,
    matches: int,
    events_per_writer: int,
) -> None:
    print("\n=== Combined stress sweep ===")
    print(f"Handlers: {urls}")
    print(f"{'Level':<20} {'Write /s':>10} {'Write p99':>10} "
          f"{'Read /s':>10} {'Read p99':>10} {'Fanout /s':>10}")
    print("-" * 72)

    for n_writers, n_readers, n_subs in SWEEP_LEVELS:
        label = f"{n_writers}w+{n_readers}r+{n_subs}s"
        w, r, s = await run_combined(
            urls, n_writers, n_readers, n_subs, duration, seed_count, matches,
            events_per_writer,
        )
        write_ps = f"{w.throughput:.1f}" if w.total else "—"
        write_p99 = f"{w.p99*1000:.0f}ms" if w.latencies else "—"
        read_ps = f"{r.throughput:.1f}" if r.total else "—"
        read_p99 = f"{r.p99*1000:.0f}ms" if r.latencies else "—"
        fanout_ps = f"{s.throughput:.1f}" if s.total else "—"
        print(f"{label:<20} {write_ps:>10} {write_p99:>10} "
              f"{read_ps:>10} {read_p99:>10} {fanout_ps:>10}")

    print()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Combined write + read + subscriber stress test. "
            "Runs all three populations simultaneously to surface GIL contention "
            "between _notify_subscribers fanout and concurrent REQ queries."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--url", nargs="+", default=["ws://localhost:9700"], dest="urls",
        help="One or more relay URLs. With several, each population's workers "
             "are round-robined across them, modeling a horizontally-scaled "
             "deployment (one URL per connection-handler process)."
    )
    parser.add_argument("--duration", type=int, default=30,
                        help="Seconds to run each population")
    parser.add_argument("--seed", type=int, default=5000,
                        help="Events to pre-populate for readers")
    parser.add_argument("--matches", type=int, default=50,
                        help="How many seeded events carry the target tag")
    parser.add_argument("--writers", type=int, default=4)
    parser.add_argument("--readers", type=int, default=4)
    parser.add_argument("--subscribers", type=int, default=4)
    parser.add_argument(
        "--events-per-writer", type=int, default=10000,
        help=(
            "Unique events pre-built per writer, never recycled. Must comfortably "
            "exceed what one writer can send in --duration seconds, or throughput "
            "will be understated (a warning prints if the pool runs out early)."
        ),
    )
    parser.add_argument(
        "--sweep", action="store_true",
        help="Sweep from 1w+1r+1s to 32w+32r+32s and print a comparison table"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.sweep:
        asyncio.run(run_sweep(
            args.urls, args.duration, args.seed, args.matches, args.events_per_writer,
        ))
    else:
        logger.info(
            "Running combined stress: %dw + %dr + %ds for %ds against %s...",
            args.writers, args.readers, args.subscribers, args.duration, args.urls,
        )
        w, r, s = asyncio.run(run_combined(
            args.urls, args.writers, args.readers, args.subscribers,
            args.duration, args.seed, args.matches, args.events_per_writer,
        ))
        print("\n--- Results ---")
        print_result(w, "Writers  (events/s, EVENT latency)")
        print_result(r, "Readers  (queries/s, REQ-to-EOSE)")
        print_result(s, "Subscribers (fanout events received)")


if __name__ == "__main__":
    main()
