# 028 — SQL query filtering

**Previous commit**: 10489b7fda6c9d7a0a0c3fb420d89020d5382bb0

## What changed

Refactored `EventStorage.query()` to build SQL WHERE clauses instead of
loading all rows and filtering in Python. The filter fields `ids`,
`authors`, `kinds`, `since`, `until`, and `limit` are now translated into
parameterized SQL. Ordering (`ORDER BY created_at DESC, id ASC`) also
happens in SQL. Tag filters (`#<letter>`) remain in Python because tags
are stored as a JSON blob.

The `matches_filter` import was removed from `storage.py` — it is no
longer used there. It remains in `server.py` for real-time broadcast
filtering, which operates on events already in memory.

## Why

The previous implementation fetched every row from the database and
filtered in Python for every query. This is unnecessary work — the
database already has the data and indexes to answer these queries
directly. This is a design correctness fix, not a performance
optimization that needed profiling to justify.

## Decisions made

- **Dual filtering paths are acceptable.** SQL for stored-event queries
  and Python (`matches_filter`) for real-time broadcast. The split is
  inherent: you can't use SQL for events that haven't been stored yet
  (broadcast). Both paths are exercised by the existing test suite, so
  divergence will be caught.

- **Tag filters stay in Python for now.** Tags are stored as a JSON blob
  in a single column. Pushing tag filtering into SQL would require either
  a separate tag index table or SQLite JSON functions. Neither is
  justified until a test or stress test demands it.

- **No new tests added.** This is a pure refactor under a green suite
  (62 tests). The existing filter tests cover all SQL-translated fields
  and verify correctness through both the stored-event and real-time
  paths.

## Next step

Tag index table if stress tests show tag filtering as a bottleneck, or
stress testing infrastructure to surface real performance constraints.
