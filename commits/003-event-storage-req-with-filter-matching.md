# 003 — Event storage and REQ with filter matching

**Previous commit**: afd85ea

## What changed

The relay now stores accepted events in memory and supports the REQ message
flow per NIP-01:

1. **Event storage** — validated events are appended to an in-memory list on
   the server instance.
2. **REQ handling** — when a client sends `["REQ", <sub_id>, <filter>, ...]`,
   the relay returns matching stored events as `["EVENT", <sub_id>, <event>]`,
   followed by `["EOSE", <sub_id>]` to signal end of stored events.
3. **Filter matching** — two filter fields are supported so far:
   - `kinds`: match events by kind number.
   - `ids`: match events by event id.
   - An empty filter matches everything. Multiple filters per REQ are OR'd
     together; conditions within a filter are AND'd (per NIP-01).

New tests:
- `test_req_returns_stored_event_and_eose` — publish then REQ with empty filter.
- `test_req_filters_by_kind` — two events with different kinds, filter for one.
- `test_req_filters_by_ids` — two events, filter by specific id.

## Why

NIP-01 defines REQ as the primary way clients retrieve events from a relay.
Without storage and retrieval, the relay is write-only. Filter matching is
essential — without it, every REQ returns the entire event set.

## Decisions made

- **In-memory list for storage.** Simplest thing that works. No indexing,
  no persistence. A future test requiring performance or durability will
  force this to change.
- **`matches_filter` extracted to `relay/event.py`.** Filter logic is
  event-centric and will grow as more filter fields are added — it belongs
  with event utilities, not in the server's connection handler.
- **Multiple filters per REQ supported from the start.** NIP-01 says
  `["REQ", <sub_id>, <filter1>, <filter2>, ...]` with OR semantics across
  filters. This fell out naturally from `message[2:]` and costs nothing.
- **Rule 8 added to INSTRUCTIONS.md**: keep docstrings current when classes
  or functions change significantly.
- **`make_event` helper now accepts `kind` parameter** for test flexibility.

## Next step

Continue filter matching with `authors`, then `since`/`until`/`limit`. After
filters are reasonably complete, the next NIP-01 feature is real-time
subscriptions — new events pushed to open REQ subscriptions.
