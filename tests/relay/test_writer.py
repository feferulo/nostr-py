import asyncio
from contextlib import suppress

import pytest
from coincurve import PrivateKey

from nostr.event import make_event
from relay.write_queue import WriteQueue
from relay.writer import Writer


@pytest.mark.asyncio
async def test_writer_processes_submitted_event(storage, store_event):
    """A Writer looping in the background picks up an event submitted via
    WriteQueue, applies the write policy (StoreEvent), and replies with
    the result — the same round trip a real multi-process deployment
    relies on, exercised here over the real Redis container rather than
    a direct in-process call."""
    queue = WriteQueue()
    writer = Writer(queue, store_event)
    writer_task = asyncio.create_task(writer.run())

    try:
        sk = PrivateKey()
        event = make_event(sk, kind=1)

        result = await asyncio.wait_for(queue.submit(event), timeout=2)

        assert result == {"ok": True, "reason": "", "stored": True}
        assert storage.has(event["id"])
    finally:
        writer_task.cancel()
        with suppress(asyncio.CancelledError):
            await writer_task


@pytest.mark.asyncio
async def test_writer_reports_duplicate_without_restoring(storage, store_event):
    """Submitting the same event twice through the Writer surfaces the
    same duplicate/not-stored result StoreEvent would give directly."""
    queue = WriteQueue()
    writer = Writer(queue, store_event)
    writer_task = asyncio.create_task(writer.run())

    try:
        sk = PrivateKey()
        event = make_event(sk, kind=1)

        first = await asyncio.wait_for(queue.submit(event), timeout=2)
        second = await asyncio.wait_for(queue.submit(event), timeout=2)

        assert first["stored"] is True
        assert second == {
            "ok": True, "reason": "duplicate: already have this event", "stored": False
        }
    finally:
        writer_task.cancel()
        with suppress(asyncio.CancelledError):
            await writer_task
