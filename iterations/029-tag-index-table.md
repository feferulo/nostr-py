# 029 — Tag index table

**Previous commit**: 2e0f8352de7a33d59421976aa6724669488035d0

## What changed

Added an `event_tags` table to index single-letter tags, as expected by
NIP-01. Tag filters (`#e`, `#p`, etc.) now resolve entirely in SQL via
a subquery against this table, eliminating the Python-side
`_matches_tag_filters` method. All query filtering is now in SQL.

Schema:
- `event_tags(event_id, tag_name, tag_value)` with an index on
  `(tag_name, tag_value)`.

On insert (`add`), single-letter tags are extracted and written to
`event_tags`. On replacement/addressable delete, tags are cleaned up
via a `_delete_event` helper that removes from both tables.

Removed the `d_tag` column from the `events` table. It was added in
iteration 024 to avoid parsing JSON tags on every addressable lookup.
With `event_tags` now indexing `d` tags, `store_addressable` queries
the tag table directly — JOIN when a `d` tag value exists, `NOT EXISTS`
when it doesn't. The `_extract_d_tag` helper was also removed.

## Why

NIP-01 states: "all single-letter (only english alphabet letters: a-z,
A-Z) key tags are expected to be indexed by relays." The previous
implementation stored tags only as a JSON blob and filtered in Python
after fetching rows — functionally correct but not indexed as the spec
expects.

## Decisions made

- **Separate `event_tags` table, not JSON extraction.** SQLite has JSON
  functions, but a normalized table with a proper index is simpler to
  query and gives the database optimizer real work to do. The JSON
  `tags` column is retained for reconstructing full events on read.

- **Only single-letter alphabetic tags are indexed.** Per NIP-01, only
  single-letter keys are expected to be indexed. Multi-letter tag names
  are stored in the JSON blob but not in `event_tags`.

- **`_delete_event` helper.** Replaceable and addressable event
  replacement now goes through a single method that deletes from both
  `event_tags` and `events`, keeping the cleanup in one place.

- **No foreign key enforcement at the SQLite level.** SQLite requires
  `PRAGMA foreign_keys = ON` per connection for FK enforcement. We use
  `REFERENCES` as documentation but rely on explicit deletes via
  `_delete_event`. Adding the pragma is a future option if needed.

- **`d_tag` column removed.** The `event_tags` table made it redundant.
  `store_addressable` queries `event_tags` for the `d` tag value.
  Eliminates a denormalized column and its extraction logic.

- **Missing `d` tag treated as empty string for addressable events.**
  An addressable event with no `d` tag and one with `["d", ""]` are
  the same identity. When `store_addressable` receives an event without
  a `d` tag, it inserts a synthetic `("d", "")` row into `event_tags`
  so future lookups via JOIN find it. This matches the old `d_tag`
  column behavior where `_extract_d_tag` returned `""` for both cases.

## Next step

Stress testing infrastructure to surface real performance constraints
under concurrent connections and load.
