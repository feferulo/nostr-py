import asyncio
import json

import pytest
import websockets
from coincurve import PrivateKey

from nostr.event import make_event


@pytest.mark.asyncio
async def test_req_multiple_filters_or_logic(relay_server):
    """
    NIP-01: "A REQ message may contain multiple filters. In this case,
    events that match any of the filters are to be returned, i.e.,
    multiple filters are to be interpreted as || conditions."
    """
    sk = PrivateKey()
    event_k1 = make_event(sk, content="kind 1", kind=1)
    event_k2 = make_event(sk, content="kind 2", kind=2)
    event_k3 = make_event(sk, content="kind 3", kind=3)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            for ev in [event_k1, event_k2, event_k3]:
                await ws.send(json.dumps(["EVENT", ev]))
                ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                assert ok[2] is True

            # Two filters: kind 1 OR kind 3
            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [1]}, {"kinds": [3]}]))

            ids = []
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                ids.append(msg[2]["id"])
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg == ["EOSE", "sub1"]
            assert set(ids) == {event_k1["id"], event_k3["id"]}


@pytest.mark.asyncio
async def test_req_filter_multiple_conditions_and_logic(relay_server):
    """
    NIP-01: "All conditions of a filter that are specified must match
    for an event for it to pass the filter, i.e., multiple conditions
    are interpreted as && conditions."
    """
    sk_alice = PrivateKey()
    sk_bob = PrivateKey()
    alice_k1 = make_event(sk_alice, content="alice kind 1", kind=1)
    alice_k2 = make_event(sk_alice, content="alice kind 2", kind=2)
    bob_k1 = make_event(sk_bob, content="bob kind 1", kind=1)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            for ev in [alice_k1, alice_k2, bob_k1]:
                await ws.send(json.dumps(["EVENT", ev]))
                ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                assert ok[2] is True

            # Filter: kind 1 AND alice's pubkey
            await ws.send(json.dumps(["REQ", "sub1", {
                "kinds": [1],
                "authors": [alice_k1["pubkey"]],
            }]))

            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg[0] == "EVENT"
            assert msg[2]["id"] == alice_k1["id"]

            eose = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert eose == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_returns_stored_event_and_eose(relay_server):
    """
    NIP-01: When a client sends ["REQ", <sub_id>, <filter>], the relay
    returns stored events matching the filter as ["EVENT", <sub_id>, <event>],
    followed by ["EOSE", <sub_id>] to signal end of stored events.

    Simplest case: one stored event, empty filter (matches everything).
    """
    sk = PrivateKey()
    event = make_event(sk)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            # Publish an event
            await ws.send(json.dumps(["EVENT", event]))
            ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok[2] is True

            # Request all events
            await ws.send(json.dumps(["REQ", "sub1", {}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_kind(relay_server):
    """
    NIP-01: A filter with "kinds" returns only events whose kind is in the list.
    "All conditions of a filter that are specified must match for an event
    for it to pass the filter."
    """
    sk = PrivateKey()
    event_kind1 = make_event(sk, content="kind 1", kind=1)
    event_kind2 = make_event(sk, content="kind 2", kind=2)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            # Publish both events
            await ws.send(json.dumps(["EVENT", event_kind1]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", event_kind2]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only kind 2
            await ws.send(json.dumps(["REQ", "sub1", {"kinds": [2]}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event_kind2["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_ids(relay_server):
    """
    NIP-01: A filter with "ids" returns only events whose id is in the list.
    """
    sk = PrivateKey()
    event_a = make_event(sk, content="aaa")
    event_b = make_event(sk, content="bbb")

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event_a]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", event_b]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only event_b by id
            await ws.send(json.dumps(["REQ", "sub1", {"ids": [event_b["id"]]}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event_b["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_authors(relay_server):
    """
    NIP-01: A filter with "authors" returns only events whose pubkey is
    in the list.
    """
    sk_alice = PrivateKey()
    sk_bob = PrivateKey()
    event_alice = make_event(sk_alice, content="from alice")
    event_bob = make_event(sk_bob, content="from bob")

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", event_alice]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", event_bob]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only bob's events
            await ws.send(json.dumps(["REQ", "sub1", {"authors": [event_bob["pubkey"]]}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[1] == "sub1"
            assert msg1[2]["id"] == event_bob["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_since(relay_server):
    """
    NIP-01: A filter with "since" returns only events with created_at
    greater than or equal to the since value.
    """
    sk = PrivateKey()
    old_event = make_event(sk, content="old", created_at=1000)
    new_event = make_event(sk, content="new", created_at=2000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", old_event]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", new_event]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only events from timestamp 1500 onwards
            await ws.send(json.dumps(["REQ", "sub1", {"since": 1500}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[2]["id"] == new_event["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_until(relay_server):
    """
    NIP-01: A filter with "until" returns only events with created_at
    less than or equal to the until value.
    """
    sk = PrivateKey()
    old_event = make_event(sk, content="old", created_at=1000)
    new_event = make_event(sk, content="new", created_at=2000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            await ws.send(json.dumps(["EVENT", old_event]))
            ok1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok1[2] is True

            await ws.send(json.dumps(["EVENT", new_event]))
            ok2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ok2[2] is True

            # Request only events up to timestamp 1500
            await ws.send(json.dumps(["REQ", "sub1", {"until": 1500}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[2]["id"] == old_event["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]


@pytest.mark.asyncio
async def test_req_filters_by_limit(relay_server):
    """
    NIP-01: A filter with "limit" returns at most that many events,
    from the latest ones.
    """
    sk = PrivateKey()
    event1 = make_event(sk, content="first", created_at=1000)
    event2 = make_event(sk, content="second", created_at=2000)
    event3 = make_event(sk, content="third", created_at=3000)

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            for ev in [event1, event2, event3]:
                await ws.send(json.dumps(["EVENT", ev]))
                ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                assert ok[2] is True

            # Request with limit 2 — should get the 2 most recent
            await ws.send(json.dumps(["REQ", "sub1", {"limit": 2}]))

            received_ids = []
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                received_ids.append(msg[2]["id"])
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg == ["EOSE", "sub1"]
            assert len(received_ids) == 2
            assert event3["id"] in received_ids
            assert event2["id"] in received_ids


@pytest.mark.asyncio
async def test_req_limit_tiebreak_by_id(relay_server):
    """
    NIP-01: "in the case of ties the event with the lowest id (first in
    lexical order) should be first."

    We publish three events with the same created_at in descending id
    order, then request limit=2. The relay must return the two with the
    lowest ids, in lexical order — not insertion order.
    """
    sk = PrivateKey()
    events = [make_event(sk, content=f"msg{i}", created_at=1000) for i in range(20)]
    by_id = sorted(events, key=lambda e: e["id"])
    # Pick 3 events and publish them in REVERSE id order so insertion
    # order disagrees with the expected lexical tiebreak order.
    chosen = [by_id[2], by_id[1], by_id[0]]

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            for ev in chosen:
                await ws.send(json.dumps(["EVENT", ev]))
                ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                assert ok[2] is True

            await ws.send(json.dumps(["REQ", "sub1", {"limit": 2}]))

            received_ids = []
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            while msg[0] == "EVENT":
                received_ids.append(msg[2]["id"])
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))

            assert msg == ["EOSE", "sub1"]
            assert len(received_ids) == 2
            assert received_ids == [by_id[0]["id"], by_id[1]["id"]]


@pytest.mark.asyncio
async def test_req_filters_by_tag(relay_server):
    """
    NIP-01: '#<single-letter>' filter matches events that have a tag
    with that letter where "the event and filter condition values must
    have at least one item in common."
    """
    sk = PrivateKey()
    target_pubkey = "aa" * 32
    other_pubkey = "bb" * 32
    event_tagged = make_event(sk, content="tagged", tags=[["p", target_pubkey]])
    event_other = make_event(sk, content="other", tags=[["p", other_pubkey]])
    event_no_tags = make_event(sk, content="no tags")

    async with relay_server.run():
        async with websockets.connect(relay_server.uri) as ws:
            for ev in [event_tagged, event_other, event_no_tags]:
                await ws.send(json.dumps(["EVENT", ev]))
                ok = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                assert ok[2] is True

            # Filter for events tagged with target_pubkey under "p"
            await ws.send(json.dumps(["REQ", "sub1", {"#p": [target_pubkey]}]))

            msg1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg1[0] == "EVENT"
            assert msg1[2]["id"] == event_tagged["id"]

            msg2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert msg2 == ["EOSE", "sub1"]
