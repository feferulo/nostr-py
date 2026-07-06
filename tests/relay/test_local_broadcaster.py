import asyncio

import pytest

from relay.broadcaster import LocalBroadcaster


@pytest.mark.asyncio
async def test_published_event_is_received_by_subscriber():
    """Same contract as RedisBroadcaster's own test (test_broadcaster.py):
    a subscriber that starts listening before publish() is called
    receives the exact event that was published. LocalBroadcaster must
    satisfy this identically so RelayServer never needs to know or care
    which one it's holding."""
    broadcaster = LocalBroadcaster()
    subscription = await broadcaster.subscribe()

    event = {"id": "abc123", "kind": 1, "content": "hello"}
    await broadcaster.publish(event)

    received = await asyncio.wait_for(subscription.__anext__(), timeout=2)
    assert received == event


@pytest.mark.asyncio
async def test_multiple_published_events_are_received_in_order():
    """FIFO ordering, matching how a single Redis pub/sub subscriber sees
    messages in the order they were published."""
    broadcaster = LocalBroadcaster()
    subscription = await broadcaster.subscribe()

    await broadcaster.publish({"id": "1"})
    await broadcaster.publish({"id": "2"})
    await broadcaster.publish({"id": "3"})

    received = [
        await asyncio.wait_for(subscription.__anext__(), timeout=2)
        for _ in range(3)
    ]
    assert received == [{"id": "1"}, {"id": "2"}, {"id": "3"}]
