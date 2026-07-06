"""Writer: the single process that owns storage in a multi-process
deployment. Consumes validated events submitted via WriteQueue by
connection-handling processes, applies the NIP-01 write policy through
whatever write_submitter it's given (StoreEvent in practice — see
relay/store_event.py's own docstring on why this is reused, not
reimplemented), and replies with the result."""

import argparse
import asyncio

from relay.storage import EventStorage
from relay.store_event import StoreEvent, WriteSubmitter
from relay.write_queue import WriteQueue


class Writer:
    def __init__(self, queue: WriteQueue, write_submitter: WriteSubmitter):
        self._queue = queue
        self._write_submitter = write_submitter

    async def run(self) -> None:
        while True:
            event = await self._queue.receive()
            result = await self._write_submitter.submit(event)
            await self._queue.reply(event["id"], result)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Nostr relay writer process — the single process that "
                     "owns storage in a multi-process deployment."
    )
    parser.add_argument(
        "--db", required=True,
        help="SQLite database path, shared with connection-handling processes. "
             "Must be a real file path — ':memory:' is private to this process "
             "and won't be visible to any connection handler."
    )
    parser.add_argument("--redis-url", default="redis://localhost:6379")
    return parser.parse_args()


async def _main() -> None:
    args = _parse_args()
    if args.db == ":memory:":
        raise SystemExit(
            "--db must be a real file path shared with connection-handling "
            "processes; ':memory:' only exists within this process."
        )
    storage = EventStorage(args.db)
    store_event = StoreEvent(storage)
    queue = WriteQueue(args.redis_url)
    writer = Writer(queue, store_event)
    print(f"Writer running against db={args.db}, redis={args.redis_url}")
    await writer.run()


if __name__ == "__main__":
    asyncio.run(_main())
