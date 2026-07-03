import asyncio

import pytest

from relay.broadcaster import RedisBroadcaster


@pytest.mark.asyncio
async def test_published_event_is_received_by_subscriber():
    """A subscriber that starts listening before publish() is called
    receives the exact event that was published — the basic contract the
    Broadcaster port exists to provide, whether the publisher and
    subscriber are in the same process or not (Redis pub/sub doesn't
    special-case a client subscribing to its own channel)."""
    broadcaster = RedisBroadcaster()
    subscription = await broadcaster.subscribe()

    event = {"id": "abc123", "kind": 1, "content": "hello"}
    await broadcaster.publish(event)

    received = await asyncio.wait_for(subscription.__anext__(), timeout=2)
    assert received == event
