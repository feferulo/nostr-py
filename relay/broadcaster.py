"""Redis-backed pub/sub broadcaster for cross-process event fanout."""

import json

import redis.asyncio as redis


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
        self._redis = redis.from_url(url)

    async def publish(self, event: dict) -> None:
        await self._redis.publish(self.CHANNEL, json.dumps(event))

    async def subscribe(self) -> BroadcastSubscription:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(self.CHANNEL)
        return BroadcastSubscription(pubsub)
