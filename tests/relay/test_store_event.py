import pytest
from coincurve import PrivateKey

from nostr.event import make_event
from relay.storage import EventStorage
from relay.store_event import StoreEvent


@pytest.mark.asyncio
async def test_submit_new_event_stores_and_accepts():
    storage = EventStorage(":memory:")
    store_event = StoreEvent(storage)
    sk = PrivateKey()
    event = make_event(sk, kind=1)

    result = await store_event.submit(event)

    assert result == {"ok": True, "reason": "", "stored": True}
    assert storage.has(event["id"])


@pytest.mark.asyncio
async def test_submit_duplicate_event_is_accepted_but_not_stored_again():
    storage = EventStorage(":memory:")
    store_event = StoreEvent(storage)
    sk = PrivateKey()
    event = make_event(sk, kind=1)

    first = await store_event.submit(event)
    second = await store_event.submit(event)

    assert first["stored"] is True
    assert second == {
        "ok": True, "reason": "duplicate: already have this event", "stored": False
    }


@pytest.mark.asyncio
async def test_submit_replaceable_event_keeps_only_latest():
    """Proves submit() dispatches replaceable kinds to
    EventStorage.store_replaceable rather than the plain add() path —
    full NIP-01 replaceable semantics (tie-breaking, kind ranges, etc.)
    are covered end-to-end in test_replaceable.py; this is just checking
    submit() routes to the right mechanism."""
    storage = EventStorage(":memory:")
    store_event = StoreEvent(storage)
    sk = PrivateKey()
    old_event = make_event(sk, kind=0, created_at=1000)
    new_event = make_event(sk, kind=0, created_at=2000)

    await store_event.submit(old_event)
    await store_event.submit(new_event)

    matched = storage.query([{"kinds": [0]}])
    assert [e["id"] for e in matched] == [new_event["id"]]


@pytest.mark.asyncio
async def test_submit_addressable_event_keeps_only_latest_per_d_tag():
    """Same idea as the replaceable test, for the store_addressable
    dispatch path — full semantics covered in test_addressable.py."""
    storage = EventStorage(":memory:")
    store_event = StoreEvent(storage)
    sk = PrivateKey()
    old_event = make_event(sk, kind=30000, created_at=1000, tags=[["d", "x"]])
    new_event = make_event(sk, kind=30000, created_at=2000, tags=[["d", "x"]])

    await store_event.submit(old_event)
    await store_event.submit(new_event)

    matched = storage.query([{"kinds": [30000]}])
    assert [e["id"] for e in matched] == [new_event["id"]]
