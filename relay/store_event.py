"""StoreEvent: the canonical NIP-01 write policy — decide accept/reject
and persist a non-ephemeral event accordingly. Exposed as
submit(event) -> {"ok", "reason", "stored"}, the same shape a Redis-backed
WriteQueue satisfies for a multi-process deployment, so RelayServer (or a
future Writer process consuming from the queue) can use either
interchangeably. A future Writer process should wrap this same class
rather than reimplementing its policy against the queue directly."""

from typing import Protocol

from relay.event import KindType, kind_type
from relay.storage import EventStorage


class WriteSubmitter(Protocol):
    """What RelayServer needs from whatever it's given for writes —
    satisfied structurally by StoreEvent, WriteQueue, and test fakes
    alike, with no shared base class required."""

    async def submit(self, event: dict) -> dict: ...


class StoreEvent:
    def __init__(self, storage: EventStorage):
        self._storage = storage

    async def submit(self, event: dict) -> dict:
        if self._storage.has(event["id"]):
            return {"ok": True, "reason": "duplicate: already have this event", "stored": False}

        match kind_type(event["kind"]):
            case KindType.REPLACEABLE:
                self._storage.store_replaceable(event)
            case KindType.ADDRESSABLE:
                self._storage.store_addressable(event)
            case _:
                self._storage.add(event)

        return {"ok": True, "reason": "", "stored": True}
