# 004 — Complete REQ filter matching

**Previous commit**: 99fce46

## What changed

The relay now supports all NIP-01 filter fields for REQ queries:

- **authors**: match events by pubkey.
- **since**: match events with `created_at >= since`.
- **until**: match events with `created_at <= until`.
- **limit**: return at most N events per filter, selecting the most recent.
  Ties in `created_at` are broken by lowest event id (lexical order), per
  NIP-01: "in the case of ties the event with the lowest id (first in
  lexical order) should be first."

Previously supported: `ids`, `kinds`.

New tests:
- `test_req_filters_by_authors` — two authors, filter for one.
- `test_req_filters_by_since` — two timestamps, filter for recent.
- `test_req_filters_by_until` — two timestamps, filter for old.
- `test_req_filters_by_limit` — three events, limit to two most recent.
- `test_req_limit_tiebreak_by_id` — same timestamp, verify lexical id
  tiebreak ordering.

The spec was rechecked against NIP-01 before committing to verify all
matching rules (>=, <=, AND within filter, OR across filters, limit
semantics) are correctly implemented.

## Why

NIP-01 defines these filter fields as the core query mechanism. Without
them the relay can only return all events or filter by id/kind, which
isn't useful for real clients.

## Decisions made

- **`limit` is applied per filter, not globally.** Each filter in a REQ
  independently selects its top-N events. Results are deduplicated across
  filters before sending.
- **Sort key uses `(-created_at, id)`.** Negating `created_at` gives
  descending time order; `id` as secondary key gives ascending lexical
  order for tiebreaks, matching the spec in a single sort pass.
- **`#<tag>` filters not yet implemented.** No test demands them yet.
  They'll be added when needed (Rule 2).

## Next step

The remaining NIP-01 client message is CLOSE (terminate a subscription).
Before that's meaningful, we need real-time subscriptions — new events
pushed to clients with open REQs — since CLOSE has nothing to close
without them.
