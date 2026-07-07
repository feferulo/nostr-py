"""Redis-backed request/reply queue routing validated events from
connection-handling processes to the single writer process that owns
storage."""

import json

import redis.asyncio as redis


class WriteQueue:
    QUEUE_KEY = "nostr:write-queue"
    REPLY_KEY_PREFIX = "nostr:write-reply:"

    def __init__(self, url: str = "redis://localhost:6379"):
        # socket_timeout=None disables the client's own independent socket
        # read timeout (defaults to 5s), which would otherwise kill the
        # connection out from under a legitimately long-blocking BLPOP —
        # e.g. receive()'s timeout=0 ("block forever") is a Redis-protocol
        # timeout, not a client-socket one, and the two are unrelated.
        # socket_connect_timeout=None disables the same client's separate
        # 5s timeout for *establishing* new pooled connections, found under
        # heavy concurrent load (many connection-handler processes, each
        # with many writers, all opening WriteQueue connections at once) —
        # transient contention made individual TCP handshakes occasionally
        # slower than 5s, not because Redis was actually unreachable.
        self._redis = redis.from_url(url, socket_timeout=None, socket_connect_timeout=None)

    async def submit(self, event: dict, timeout: float = 5.0) -> dict:
        """Called by a connection handler: enqueue the event for the writer,
        then block for its reply."""
        reply_key = f"{self.REPLY_KEY_PREFIX}{event['id']}"
        await self._redis.rpush(self.QUEUE_KEY, json.dumps(event))
        result = await self._redis.blpop([reply_key], timeout=timeout)
        if result is None:
            raise TimeoutError(f"No reply for event {event['id']} within {timeout}s")
        _, raw = result
        return json.loads(raw)

    async def receive(self) -> dict:
        """Called by the writer: block until the next submitted event."""
        result = await self._redis.blpop([self.QUEUE_KEY], timeout=0)
        assert result is not None  # timeout=0 blocks forever, so this always returns a value
        _, raw = result
        return json.loads(raw)

    async def reply(self, event_id: str, result: dict) -> None:
        """Called by the writer after processing: deliver the result to
        whichever handler is blocked in submit() for this event."""
        reply_key = f"{self.REPLY_KEY_PREFIX}{event_id}"
        await self._redis.rpush(reply_key, json.dumps(result))
        await self._redis.expire(reply_key, 30)
