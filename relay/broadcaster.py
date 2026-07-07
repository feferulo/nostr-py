"""Broadcasters for event fanout: LocalBroadcaster for a single process,
RedisBroadcaster for fanout across processes."""

import asyncio
import json
from typing import AsyncIterator, Protocol

import redis.asyncio as redis


class Broadcaster(Protocol):
    """What RelayServer needs for fanout — satisfied structurally by
    LocalBroadcaster, RedisBroadcaster, and test fakes alike."""

    async def publish(self, event: dict) -> None: ...
    async def subscribe(self) -> AsyncIterator[dict]: ...


class QueueSubscription:
    """An active subscription to a LocalBroadcaster, yielding published
    events as plain dicts — same calling convention as
    BroadcastSubscription, so RelayServer never needs to know which
    Broadcaster it's holding."""

    def __init__(self, queue: "asyncio.Queue[dict]"):
        self._queue = queue

    def __aiter__(self) -> "QueueSubscription":
        return self

    async def __anext__(self) -> dict:
        return await self._queue.get()


class LocalBroadcaster:
    """In-process fanout backed by an asyncio.Queue. Only works within a
    single process — an asyncio.Queue is in-memory and can't be shared
    across processes, unlike RedisBroadcaster. Exactly one consumer is
    expected per instance (RelayServer's own background subscribe task),
    which is why a plain single-consumer Queue is sufficient here."""

    def __init__(self):
        self._queue: "asyncio.Queue[dict]" = asyncio.Queue()

    async def publish(self, event: dict) -> None:
        await self._queue.put(event)

    async def subscribe(self) -> QueueSubscription:
        return QueueSubscription(self._queue)


class BroadcastSubscription:
    """An active subscription to a Broadcaster's channel, yielding
    published events as plain dicts. Hides Redis's message envelope
    (type/channel/data) from callers."""

    def __init__(self, pubsub: redis.client.PubSub):
        self._pubsub = pubsub

    def __aiter__(self) -> "BroadcastSubscription":
        return self

    async def __anext__(self) -> dict:
        while True:
            message = await self._pubsub.get_message(
                ignore_subscribe_messages=True, timeout=None
            )
            if message is not None:
                return json.loads(message["data"])


class RedisBroadcaster:
    """Publishes events to, and subscribes for events from, a Redis pub/sub
    channel shared across relay processes."""

    CHANNEL = "nostr:events"

    def __init__(self, url: str = "redis://localhost:6379"):
        # Same reasoning as WriteQueue: disable the client's own independent
        # socket read/connect timeouts (5s each by default) so only our own
        # explicit blocking (subscribe()'s indefinite get_message) and actual
        # network conditions govern behavior, not an unrelated client default.
        self._redis = redis.from_url(url, socket_timeout=None, socket_connect_timeout=None)

    async def publish(self, event: dict) -> None:
        await self._redis.publish(self.CHANNEL, json.dumps(event))

    async def subscribe(self) -> BroadcastSubscription:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(self.CHANNEL)
        return BroadcastSubscription(pubsub)
