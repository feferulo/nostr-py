import asyncio

import pytest

from relay.write_queue import WriteQueue


@pytest.mark.asyncio
async def test_submit_returns_the_writers_reply():
    """submit() blocks until something calls receive() then reply() with a
    matching event id, then returns exactly that reply — the request/reply
    contract a connection handler relies on to know what OK to send back."""
    queue = WriteQueue()

    async def fake_writer():
        received = await queue.receive()
        await queue.reply(received["id"], {"stored": True, "reason": ""})

    writer_task = asyncio.create_task(fake_writer())

    event = {"id": "abc123", "kind": 1, "content": "hello"}
    result = await asyncio.wait_for(queue.submit(event), timeout=2)
    await writer_task

    assert result == {"stored": True, "reason": ""}


@pytest.mark.asyncio
async def test_receive_returns_the_submitted_event():
    """receive() gets back exactly the event submit() enqueued, so the
    writer can act on it before replying."""
    queue = WriteQueue()

    event = {"id": "def456", "kind": 1, "content": "world"}
    submit_task = asyncio.create_task(queue.submit(event))

    received = await asyncio.wait_for(queue.receive(), timeout=2)
    assert received == event

    await queue.reply(received["id"], {"stored": True, "reason": ""})
    await submit_task
